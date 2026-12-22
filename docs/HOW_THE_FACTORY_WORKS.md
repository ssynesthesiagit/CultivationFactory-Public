# How the Cultivation Factory works

This is the map of how the Factory is built and how work gets done on it. It covers two things:

1. **The work process**: how an idea becomes a tested, deployed and proven change.
2. **The software**: how the Factory app is put together, from a button press in the browser to the combat engine and the ability data.

**Who reads it:**
- The nightly structural review (a Sol lane) reads it every night.
- The owner's assistant analyses it every day.
- Both look for structural waste: work that grows per item when one shared mechanism would do it once, unused capacity, slow loops and duplicate tests.

The owner's standing rule applies to every change this document leads to:

> "we need to be fixing things at the root of causes ok? we cant just keep building layers of complication. we need to refactor but we should still make it as simple as needed."

**Measured at** (2026-11-09): game main `6df4516704` (sections 1 and 3); polis main `356fd50065` plus the live host config `batch.json`, `engines.json` and the user timers (section 2). Section 6 gives the command behind every number and says how this file stays current.

---

## 1. Goal and current approach

- **Goal:** every combat ability in the game is automated, as fast and as cheaply as possible. Combat only, efficiency first.
- **Approach:** abilities become **data**, not per-ability code. The engine should read typed fields that are checked when the data is built. It should not read printed English at runtime, and it should not need a plug-in per ability.
  - **Engine lanes (ENG)** move one runtime-text concept at a time into a required data field, with one derivation:
    - subjects;
    - expiry;
    - hit outcomes;
    - roll modifiers.
  - **Rule-family lanes** turn a whole family of leftover printed rules into data into data. Examples are headers and round limits.
  - **Data lanes** then edit reviewed data only.
- **Every merge must hold.** Every deploy is followed by a launch and a combat playtest, so nothing ships unproven.

---

## 2. The work process

### 2.1 Who does what

| Role | Who | Does |
|---|---|---|
| Owner | Chris | Sets goals and rulings, playtests, approves owner-level choices. |
| Lead | Ino (Claude, T3 thread) | Turns goals into jobs, writes lane briefs, decides pipeline questions, triages the nightly review, reports to the owner. |
| Overseer | Wang | Gates designs and reviews, signs off the nightly triage, screens what becomes public. |
| Infra | Konishi | Builds and fixes the pipeline, tools and host. Implements signed-off nightly-review findings. |
| Manager | `manager.py` (Sol sub-lead) | Files per-ability `MGR-*` lanes from the ledger. |
| Worker lanes | Sol, Terra, Haiku, DeepSeek, MiniMax, free models | Do one job on one branch inside a sandbox. Each writes `fix/<LABEL>.report.md`. |
| Review daemons | 6 × `factory-reviewdaemon@N` | Run the model review of each lane's branch. |
| Flow watch | `flow-watch.service` | Watches every stage and pages the lead when something sits too long. Read-only. |

Each action has **one assignee** (CLAIM1); everyone else is FYI. Ability jobs come from the game ledger (`game_ledger.py next`). A branch claims its rows with `branch_pipeline.py add --rows`, and two live branches cannot hold the same row.

**Engine caps.** The owner's ceilings: Sol 4, Terra 6 (Terra max counts as Terra), DeepSeek 4, Haiku 6, MiniMax 1, free models uncapped. The live caps are in `~/.local/state/factory-pipeline/engines.json` (host-owned) and may sit below a ceiling; 0 means that engine is off. Each engine id has its own cap (`pi-haiku` and `claude-haiku-5-5` are separate). Read them with the command in section 6; this file does not copy them.

Bug hunts run on free models. The free models are the ones each Command Code login's own catalog (`commandcode --list-models`) marks FREE at that moment (FREERETIRED1), so a model Command Code retires stops being launched. A pilot of one or two lanes comes before any fan-out.

### 2.2 From idea to proven deploy

```mermaid
flowchart TD
    O[Owner goal or ruling] --> L[Lead: job from the game ledger]
    NR[Nightly structural review] --> T[Lead triage] --> W1{Wang sign-off}
    W1 -- signed --> K[Konishi implements] --> L
    L --> B["Brief: fix/LABEL.prompt<br/>symptom, root cause, files, checks,<br/>worktree line"]
    B --> Q["pueue group lanes<br/>(lane-cap: memory gate)"]
    Q --> LN["Worker lane in lane-box sandbox<br/>own branch + worktree, one heavyq test submission"]
    LN --> R1[Report: fix/LABEL.report.md]
    R1 --> S2["Stage 2: model review<br/>(rules branches: Luna first, Sol confirms)"]
    S2 -- "MERGE AFTER FIXES / DO NOT MERGE" --> FX["Fix round<br/>review + owner addendum"] --> LN
    S2 -- MERGE --> GS["Guard screen<br/>branch merged alone on main, guards run"]
    GS -- fail --> FX
    GS -- pass --> S3["Stage 3: merge batch int/DATE-ID<br/>sizes from batch.json, generated files rebuilt"]
    S3 --> TS["Batch tests via heavyq<br/>in file chunks (batch.json)"]
    TS -- red --> ISO["Isolation: find the branch that broke it"] --> FX
    TS -- green --> S4["Stage 4: deploy when no fight is running<br/>smoke, ff main, restart, push, sync Tabik"]
    S4 --> DP["Launch + combat playtest<br/>deploy_play.py on the live commit"]
    DP --> PR[Lead sends the owner the proof]
    FW([Flow watch]) -. pages .-> L
```

### 2.3 Pipeline stages (`polis/tools/branch_pipeline.py`, `factory-branch-pipeline.service`)

| Stage | What happens | Key states |
|---|---|---|
| 1. Observe | Each tick reads lanes, branches, reports and reviews. | `running`, `reported`, `exited_no_report`, `no_commits` |
| 2. Review and fix | When the lane exits, a model reviews its branch. A rules branch reviewed by Luna gets an independent Sol confirm. A blocking review starts a fix round with the review and any owner addendum, up to the round cap; `allow` adds rounds. | `reviewing`, `confirm` (Luna said MERGE, the Sol confirm is next), `confirming` (the Sol confirm is running), `fixes`, `fixing`, `rejected`, `needs_lead` |
| Tool screen | A branch that changes export or CI tooling waits for Wang to sign its tip (TOOLSCREEN1). `ci/*` branches take this same hold; they have no stage of their own. | `wang_screen` |
| 3. Batch and test | Approved branches each pass a guard screen alone on main. Then they are packed into `int/<date>-<id>`. The batch's maximum and minimum size, the wait for the minimum and the test chunk size come from the live `/var/tmp/auto-audit/pipeline/batch.json`; the constants in `branch_pipeline.py` are only defaults that file overrides. The generated authority is rebuilt and committed once. The batch's tests run (2.4). A red batch goes to isolation. | `merge`, `batched`, `testing`, `tested`, `batch_failed` |
| 4. Deploy and clean up | Only when no fight is running (`deploy_guard`):<br>1. deploy smoke on the exact tree;<br>2. `git merge --ff-only` into main;<br>3. restart `cultivation-factory.service`;<br>4. `lead-push factory` (private GitHub);<br>5. Tabik ff;<br>6. queue the launch + combat playtest;<br>7. clean up worktrees. | `merged` |

Every stage name and its meaning is the `NEXT` table in `branch_pipeline.py`; the names above are the common ones.

The lead can steer any branch with `hold`, `release`, `allow`, `pin <engine>`, `express`, `drop`, or a lead review. A lead review is `**Verdict: MERGE**`, plus a `.review.log` bound to the reviewed commit. A drop stands until the lead re-adds the branch with `add --readd`; any other `add` on a dropped branch is refused and logged.

### 2.4 Tests

```mermaid
flowchart TD
    CH["Batch changes"] --> SEL["batch_test_files:<br/>changed test files<br/>+ readers of changed data<br/>+ every test the changed code reaches"]
    SEL --> HQ["heavyq.py run<br/>(whole files, chunked per batch.json)"]
    HQ --> CR{"ci_route:<br/>can the file run publicly?"}
    CR -- yes --> PUB["Public CI on the public mirror<br/>(GitHub Actions, sharded)"]
    CR -- no --> PRIV["Private: Tabik first, else this host"]
    PUB --> RES[Chunk result]
    PRIV --> RES
    RES -- "fails on main too" --> MR["main_red.json record<br/>(excuses a batch on the same main; red rechecks)"]
    RES -- "fails only here" --> ISO[Isolation round]
```

- **Selection:** the engine is one import ball. So any batch that changes `APP/` code reaches most of the suite, and that is sharded on public CI. Only files that main's export runs publicly are added to a batch. The **nightly private run** covers the private files that code changes reach.
- **Lane tests:** a lane gets **one heavyq submission of at most 8 whole files**. Files it defers are covered by the batch (TESTTIER1).
  - One exception, checklist 12b: a change to `combat/typed_executor.py` or `combat/ext/__init__.py` runs the four option-listing files first, before it joins a batch.
- **Public CI:** a public failure does not prove main fails, because the public copy is a snapshot of one commit as it is. Main-red records live in `~/.local/state/factory-pipeline/main_red.json`. A main-red record means the id was seen failing on main's private tree (a private main-check part, the sweep's private recheck, isolation's main-alone run, an attribution's private main run (AUTOMEASURE1), or a private red recheck); a failure seen only on the public CI copy is re-run privately first and never recorded on its own. Clearing uses the same rule (MAINREDCLEAR1): an id leaves main-red only when a private run on main shows that id itself ran and passed (the post-merge private run, the sweep's private recheck, or a private red recheck), and only if it was last seen red before that run started. An id that skipped, was not found or renamed, or whose file gave no answer has no verdict: it stays red. A batch's run never clears a record, because its tree is not main and it may never land. When a public sweep passes a red file, that file's ids go to a private recheck of their own after the sweep's.
- **New tests must justify themselves:** what breaks if the test is removed, whether it is already covered, and a negative control.

### 2.5 Public mirror

- The public test mirror (`CultivationFactory-Public`) is how tests reach free public CI.
- `pubauto.timer` and `nightly-sweep.timer` export main through the mirror checkout's own tools.
- Wang screens every newly public file list (`wang-screen`) before `ci/public-test-mirror` moves.
- Nobody routes around that gate.
- `ci/public-test-mirror` only follows signed main commits (`mirror_follow`), so tooling changes reach it through main.
- Shard timings: `ci/file_seconds.json` holds the seconds of each public test file. It is refreshed by hand from the result files of a nightly public run; no job updates it.

### 2.6 Daily and nightly rhythm (local time is America/New_York)

| When | What |
|---|---|
| 01:00 | `nightly-review.timer`: the structural review lane (2.7). |
| Repeating | `nightly-private` (private test files, every 20 min), `nightly-sweep` (every 30 min), `pubauto` (mirror export, hourly at :35), `lane-clean` (merged worktrees, every 2 h). |
| 05:00 (10:00Z) | Maintenance window guard (daily, standing). |
| 07:00 | Lead daily notes. |
| 13:00Z / 13:45Z / 14:30Z | Daily rotation of Konishi, Wang and Ino: written handoff, named successor, sign-off. |
| Always | The pipeline tick, review daemons, flow watch and `pueued`. |

### 2.7 The nightly structural review loop

```mermaid
flowchart TD
    TM["01:00 nightly-review.timer"] --> EV["Evidence snapshot<br/>fix/NIGHTREV-DATE-evidence/inputs"]
    EV --> LANE["One read-only lane<br/>Sol, else Terra max, within caps"]
    LANE --> REP["Report: at most 8 findings<br/>evidence, root cause, smallest fix,<br/>saving, cost and risk"]
    REP --> TRI["Lead triage<br/>implement / defer / reject"]
    TRI --> WG{"Wang: SIGNED OFF"}
    WG --> KO["Konishi claims and builds each row<br/>Wang gates each change"]
    KO --> LED["Ledger fix/NIGHTREV/findings.md: done"]
    LED --> OWN["Morning summary to the owner"]
    LED -. "no repeats" .-> LANE
```

---

## 3. The software

### 3.1 The pieces at runtime

```mermaid
flowchart TD
    subgraph Browser
        TT["tabletop.html + tabletop.js<br/>(board, action bar, feed)"]
        SH["sheet.html + sheet.js<br/>(character sheet, pop-out)"]
        MOD["94 ES modules in static/tabletop/"]
    end
    subgraph Server ["Factory server: python -m app.main (uvicorn, 127.0.0.1:8765)"]
        API["app/api.py<br/>/api/combat/*, /api/tabletop/*"]
        TS["combat/tabletop_service.py<br/>TabletopService: one request at a time per fight"]
        CS["combat/gate5_service.py<br/>CombatService: sessions, decisions, controllers"]
        EN["combat/gate4_engine.py<br/>Gate4ControllerEngine(Gate2Engine): state, legal candidates"]
        TX["combat/typed_executor.py<br/>run_effects: 61 effect blocks in BLOCKS"]
        EXT["combat/ext/: 916 plug-ins + __init__.py<br/>5,866 @hook handlers on 640 hook names"]
        HELP["323 combat modules:<br/>legality, targeting, areas, movement,<br/>saves, damage, reactions, AI, text"]
    end
    subgraph Data ["Data on disk"]
        AUTH["authority/Tianxia_Typed_Mechanics_Authority_R1.json<br/>4,945 mechanics (generated)"]
        CHAR["characters + projects"]
        MATCH["match directories<br/>state, events, journal"]
    end
    TT -- "fetch / poll" --> API
    SH -- "fetch + BroadcastChannel to the table" --> API
    API --> TS --> CS --> EN
    EN --> TX
    TX <--> EXT
    TX --> HELP
    EN --> HELP
    TX -- "reads (cached until the file changes)" --> AUTH
    CS --> MATCH
    CS --> CHAR
```

Accepted reactions and their deferred effects share the foreground/persistent-intent rollback boundary; a failed step leaves only one durable GM refusal, without re-running the action.

The AI side lives in the same engine: `ai_policy.py`, `ai_search.py`, `ai_tactics.py`, `ai_lookahead.py` and `ai_mastermind.py`. The AI plays from the same legal candidates the engine offers a player (`ai_plays.py` reads `context.legal_candidates`).

### 3.2 One button press

```mermaid
sequenceDiagram
    participant UI as Browser (tabletop.js)
    participant API as app/api.py
    participant TS as TabletopService
    participant CS as CombatService + engine
    participant TX as typed_executor
    participant EXT as ext/ hooks
    participant FS as match directory
    UI->>API: POST act (candidate, decision, state_version)
    API->>TS: act()
    TS->>TS: take the fight's lock, check pending requests
    TS->>CS: load session, current decision
    CS->>CS: find the candidate among legal_candidates()
    CS->>TX: commit: run_effects(ctx, effects)
    loop each effect block
        TX->>EXT: hook points (after_hit, event, turn_start, ...)
        EXT-->>TX: extra or changed behaviour
    end
    TX->>FS: new state + events (state_version + 1)
    TS-->>UI: committed snapshot (menu built after, deferred)
    UI->>API: GET state / events
```

### Character finalization and interruption recovery

The publication protocol is documented in `APP/character_creation/finalization.py`.
A run builds file outputs in its own same-filesystem staging directory.
`Database.transaction(atomic=True)` makes its existing collaborators share one
live connection and rollback boundary; independent writers are never restored
from a database copy. The character rows, finalization attempt, and a
`PUBLISHING` receipt in `character_creation_runs.commit_json` commit together.
Files are then promoted with atomic renames, keeping each replaced file until
all outputs are present. Only then does the run become `CLEAN_AND_FINALIZED`.
The live write transaction spans character execution: other database writers can
wait and then fail with a database-locked error if finalization takes too long.
Retry those writes after finalization finishes. Writes launched in a separate
thread do not share the finalization transaction and face the same lock.

Startup and the next finalization recover under the same filesystem lock:
uncommitted staging is removed; a committed publishing receipt is completed,
without rerunning character creation or undoing other writers. A durable
publication failure remains `PUBLISHING` for retry, not a false rollback or
a completed character with missing files. Scratch compilation still uses a
disposable snapshot, but finalization never restores database files or the data
root.

### 3.3 How an ability becomes runnable data

```mermaid
flowchart TD
    SRC["Source text + rulings<br/>authority/typed_mechanics/<br/>splits, trigger readings"]
    REV["Reviewed data<br/>reviewed_final.d/ + reviewed_final.json"]
    G2["tools/build_typed_mechanics_authority.py"]
    OUT2["Tianxia_Typed_Mechanics_Authority_R1.json<br/>+ typed_mechanics/rules_text.json, player_text.json<br/>+ docs/plans/TYPED_MECHANICS_COVERAGE_R1.md"]
    RUN["Runtime: typed_executor + ext/"]
    SRC --> G2
    REV --> G2
    G2 --> OUT2 --> RUN
```

- The generated files are **never hand-edited**. The pipeline rebuilds them once per batch and commits "Rebuild the generated typed authority for this batch".
- Every rebuild runs the authority builder above, then two more. Last `python -m tools.automation_truth` rebuilds the 28 automation-truth reports (`docs/plans/AUTOMATION_TRUTH_*`, including the `.d/` folder). Each report embeds a hash of every audited combat source, so any combat change makes all of them stale. The public export includes reviewed, byte-pinned reports and prose-transformed copies of the JSON reports and their parts. From `APP/`, `python -m tools.automation_truth --check` checks whether the reports reproduce.
- A tree still unclean after the batch rebuild commit pauses packing (PACK.PAUSE names the paths, one page to the lead).
- *Measured:* 4,945 mechanics carry 5,389 effect entries of 561 distinct types. The most common are save (777), advantage (483), zone (397), movement (243), attack (237) and disadvantage (186).

### 3.4 Where ability behaviour lives (and where it is going)

| Layer | Today | Target |
|---|---|---|
| Typed data fields | The required field per concept is being added: ENGSUBJ1 (subjects), ENGEXPIRY1 (expiry), ENGHIT1 (hit), ENGROLL1 (roll). | Every block reads its fields; a missing field fails loud with the effect type and source id. |
| Effect blocks | 61 `block_*` functions in `typed_executor.py` (6,341 lines). | The same shared blocks, fed by data. |
| Runtime text reading | Some blocks still parse printed English with regexes at run time. | Gone: one derivation per concept writes the field at build time. |
| Plug-ins | 916 plug-ins in `combat/ext/` plus `ext/__init__.py` (14,726 lines); 5,866 hook handlers. | Shrinking: a plug-in only for what data cannot say. |

This table is the add-on-versus-engine problem: per-ability code costs new code, tests and merge clashes for every ability. ENG lanes may add only the key to a single `ext/<plug-in>.py`, never `ext/__init__.py` or hooks.

### 3.5 Size (measured at `6df4516704`)

| What | Count |
|---|---|
| `APP/combat/` entries | 328 (323 Python modules) |
| `APP/combat/ext/` | 916 plug-ins + `__init__.py` (917 `.py`) |
| Hook names / handlers | 640 / 5,866 |
| `typed_executor.py` / `ext/__init__.py` | 6,341 / 14,726 lines |
| Effect blocks | 61 |
| Typed mechanics | 4,945 |
| UI modules in `static/tabletop/` | 94 JS (`tabletop.js` 5,268 lines, `sheet.js` 2,477) |
| Test files | 3,052 `APP/tests/**/test_*.py` + 201 `APP/**/*.test.mjs` = 3,253 |
| `combat/` | `gate1`…`gate5` modules remain from the staged build-out. `combat/README.md` still describes Gate 1 only. |

---

## 4. Machines and services

| Machine | Role |
|---|---|
| **Swarmlord** (main host) | Live Factory server, pipeline, review daemons, flow watch, `pueued` lanes, `heavyq-bridge` for sandboxed test jobs, Polis board. |
| **Tabik** | Second machine: private test runs (heavyq goes to Tabik first), Tabik lanes (branch sync), the shared K3 memory. |
| **GitHub** | Private repo (`lead-push factory` after each deploy) and the public test mirror, whose Actions run public CI. |

Lanes run inside `lane-box`, a sandbox that cannot write the live checkout. They reach heavy test jobs only through the heavyq spool.

---

## 5. Known structural pressure points

These are measured or recorded facts for the reviews to weigh. They are not decisions. Rows that are already being worked are in `fix/NIGHTREV/findings.md`.

- **Per-ability code:** 916 plug-ins and 640 hook names. Each new ability has historically meant new code (NR-0001, ENG lanes under way).
- **Leftover printed rules:** these are handled one ability at a time instead of by family (NR-0002, rule-family lanes).
- **Per-ability Manager lanes:** they still run on rows that rule-family lanes will cover (NR-0003).
- **Most of the suite per batch:** one import ball means any code change reaches most of the suite. A batch's public CI run can take over an hour. A single 25-file shard ran past 60 min on 2026-11-09, so lane-run shards are now sized by planned seconds (about 10 min each; a file with no recorded time counts 70 s) rather than by file count (NR-0016).
- **Long-lived main-red records:** no alarm assigns an owner to an old main-red test (NR-0004).
- **Stale naming and docs:** `gate*` modules, and a combat README that still says Gate 1.

---

## 6. Keeping this file true

- **Game-repo changes:** a branch that alters a component, a generator or a number shown here updates this file on the same branch.
- **Polis and host changes:** a change to a stage, service, timer, cap or tool shown here comes with a paired docs branch in the game repo that updates this file. Its review names that branch. Wang gates both rules.
- **Nightly:** the review compares this file with the evidence and the code, and reports drift as a finding. The lead fixes the text, or Konishi does for infra.
- **Config is pointed at, not copied:** batch sizes and engine caps live in host files that change without a commit. Read them with the commands below.
- **Re-measuring:** every number comes from one of the commands below. Re-run the command when you touch a number, and change the "Measured at" line at the top. Count the same way every time, so a changed number means a changed system.

Game numbers (run in the game repo; `R` is the commit you measure):

```sh
R=main
git ls-tree --name-only $R APP/combat/ | wc -l                                  # APP/combat/ entries
git ls-tree --name-only $R APP/combat/ | grep -c '\.py$'                        # combat Python modules
git ls-tree -r --name-only $R APP/combat/ext | grep -c '\.py$'                  # ext/ .py (plug-ins + __init__.py)
git grep -h -E '^\s*@hook\(' $R -- 'APP/combat/ext/*.py' ':!APP/combat/ext/__init__.py' | wc -l   # hook handlers
git grep -h -E '^\s*@hook\(' $R -- 'APP/combat/ext/*.py' ':!APP/combat/ext/__init__.py' \
  | sed -E "s/^[[:space:]]*@hook\([[:space:]]*['\"]([^'\"]+).*/\1/" | sort -u | wc -l           # hook names
git show $R:APP/combat/typed_executor.py | wc -l                                # executor lines
git show $R:APP/combat/typed_executor.py | grep -cE '^def block_'               # effect blocks
git show $R:APP/combat/ext/__init__.py | wc -l                                  # ext/__init__.py lines
git ls-tree --name-only $R APP/static/tabletop/ | grep -c '\.js$'               # UI modules
git show $R:APP/static/tabletop/tabletop.js | wc -l                             # tabletop.js lines
git show $R:APP/static/tabletop/sheet.js | wc -l                                # sheet.js lines
git ls-tree -r --name-only $R APP/tests | grep -cE '(^|/)test_[^/]*\.py$'       # Python test files
git ls-tree -r --name-only $R APP | grep -c '\.test\.mjs$'                      # JS test files
git show $R:APP/authority/Tianxia_Typed_Mechanics_Authority_R1.json | python3 -c "import json, sys, collections; m = json.load(sys.stdin)['mechanics']; m = m.values() if isinstance(m, dict) else m; t = collections.Counter(e.get('type') for x in m for e in x.get('effects') or []); print(len(m), sum(t.values()), len(t), t.most_common(6))"   # mechanics, effects, types, top 6
```

Process facts (polis repo and host):

```sh
cat /var/tmp/auto-audit/pipeline/batch.json                                     # live batch sizes, wait, chunk size
python3 -c "import sys; sys.path.insert(0, 'tools'); import pipeline_engines as p; [print(e, p.cap_of(e, 'fix')) for e in ('sol', 'pi-terra', 'deepseek', 'pi-haiku', 'claude-haiku-5-5', 'pi-minimax', 'luna')]"   # live caps (run in polis)
grep -n -A 25 '^NEXT = {' tools/branch_pipeline.py                              # stage names and meanings (polis)
systemctl --user list-timers --all                                              # timer schedules (host)
```
- **What stays out:** this file is exported with `docs/` to the public test mirror (Wang screens it). Keep secrets, addresses, account names and keys out of it.

## Glossary

- **Lane:** one sandboxed model worker on one branch.
- **Brief:** `fix/<LABEL>.prompt`.
- **Addendum:** owner or lead additions applied to every later round.
- **Batch:** `int/<date>-<id>`, the merge of several approved branches (sizes in `batch.json`) that is tested as one.
- **heavyq:** the queue that runs test files on public CI, Tabik or this host.
- **ci_route:** decides public versus private for each test file.
- **Main-red:** a test that fails on main itself, recorded with ids and dates.
- **Ledger:** the game ledger of ability rows (`game_ledger.py`) and the nightly findings ledger (`fix/NIGHTREV/findings.md`).
- **ENG lane:** an engine lane that turns one runtime-text concept into a required data field.
