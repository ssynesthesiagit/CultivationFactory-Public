# P20261010-06 — saved-fight compatibility retirement

## Result and scope

This change removes engine-source compatibility approval from saved combat.
Engine and controller files can change through the normal general extension
seams. A save loads when its actual data is supported and intact; otherwise
the table shows:

> This fight was saved with an older version and can't continue — start a new one

The user can keep or explicitly delete the save. No compatibility token,
inspection, forked continuation, automatic migration, or automatic deletion is
involved. Character projects are unchanged.

The exact baseline is `main` at
`10a610670f31acafa4a00a259b2a40b7131a5ecc`. The implementation was frozen for
final validation at Git tree `b946c25be8787e2bc648bd15f016bfdb86abdc8c`.
The final documentation/evidence commit changes no application code.
The stock receipt's candidate commit is a local validation commit; its APP
subtree is the same one published in this PR.

## Retired mechanisms

| Mechanism | Change and reason it is safe to remove |
| --- | --- |
| Gate 3 executable/source identity list | Removed the per-file list covering Gate 2/3, choice authority, projections, and source-generated inputs. Loading checks saved data instead of requiring installed source bytes to match a historical version. |
| Source descriptions in `MatchLock.json` | New saves omit engine version and source-file fingerprints. Optional old description fields and `SOURCE` identities can be read but do not gate loading. `MATCH` identities still protect actual saved inputs. |
| `ControllerLock.json` creation and preflight | Removed controller/interface/policy source hashing, missing-lock refusal, and changed-source refusal. Current typed policy validation and recorded decision recovery remain. Old files are ignored and left untouched. |
| `EngineVersion.json` and version-recording calls | Removed generation and comparison of saved source-version records. They conveyed the retired approval policy, not a combat state transition. |
| `saved_fight_compat.py` | Removed inspection replay, compatibility classification/cache, approval-token derivation, continuation IDs, continuation copying/publication, and its synchronization machinery. Ordinary loading now accepts or rejects the original saved data directly. |
| Historical targeting fingerprint table | Deleted `saved_targeting_policies.json` and the executable-hash inference rules. Required targeting settings come from the creation event; missing required settings are rejected rather than guessed. |
| Special historical match allowlist | Deleted `historical_match_compat.py`, its fixed match ID and hash assertions, read-only special handling, and separate summary/export/verification branches. Every save uses the same data rules. |
| Continuation-only runtime branches | Removed continuation policy overrides, transient legacy targeting-label overrides, continuation-only history rendering, and the compatibility-file condition in incremental journal reads. Unsupported event types are rejected through the current reducer surface. |
| Approval API and UI | Removed the combat compatibility GET and continue-saved POST routes and their request model. Replaced the approval dialog with a shared unsupported-save notice and explicit Keep/Delete actions. Both tabletop and original combat screens clear stale actions and ignore late responses. |
| Lock-regime tests, fixture builder, and instructions | Deleted pure source-pin/approval/historical-continuation tests and `make_prior_cube_fixture.py`; removed only lock-specific portions of mixed tests. Real gameplay, geometry, settings, recovery, and replay tests remain. Updated `AGENTS.md` and active plans to the owner's new policy. |
| Historical capture CLI mode | Kept the existing command and argument interface. `stock` and `compare` retain their capture contract; `historical` exits with an explicit retirement explanation, without reading or modifying saved data. |

## Integrity that remains

`MatchLock.json` remains an immutable **saved-data** record. Its identity,
genesis hashes, match-local content checksums, journal sequence/hash chain,
typed event replay, committed state hashes, snapshots, and legal prepared
intent bindings still protect the fight. Its filename does not impose a lock
on editing engine source.

Filesystem writer locks, table-action locks, and settings-audit locks remain
because they prevent concurrent writes. Current controller PREPARE recovery
still must reproduce the exact recorded intent and DecisionRecord. A real
preview/commit divergence warning remains in the UI.

New saves bind saved Factory bundles and battlefields as match-local inputs.
The loader also validates existing bundle/arena/runtime shapes, creation-event
settings, and known event types before recovery writes. Malformed mechanical
or controller journal records receive the ordinary unsupported-save response.
Complete records are checked before recovering a trailing fragment, preventing
recovery from rewriting a journal that already contains an invalid complete
record.

Malformed or missing match documents do not hide an addressable save from its
owner. Listing derives the logical ID from the existing encoded/legacy
directory mapping; it never trusts a malformed document to choose the delete
target. Path confinement, collision checks, and symlink rejection remain.

## Lines removed

The frozen 106-file implementation diff against exact `main`, before the final
documentation/evidence commit, removes **4,244 lines**, adds **1,785**,
and removes **2,459 lines net**, including 18 deleted files.

| Area | Removed | Added | Net removed |
| --- | ---: | ---: | ---: |
| Runtime (`APP/combat`, `APP/app`) | 1,384 | 348 | 1,036 |
| Tests | 2,397 | 1,025 | 1,372 |
| Frontend | 126 | 217 | -91 |
| Generated artifacts, tools, CI routing, and docs | 337 | 195 | 142 |

Generated Gate 3 artifacts were rebuilt from current models. This also brings
the already-present `movement_mode`/`movement_path` intent fields into three
previously stale generated schemas; it changes no movement behavior.

## Verification

Python is **3.12.14**, Node is **v24.19.0**, with the repository's pinned
`APP/requirements/requirements-dev.txt` dependencies. The root README links
installation and acceptance instructions but does not prescribe a pytest
command. Python tests therefore use the repository CI convention: run from
`APP`, `python -m pytest -q -p no:cacheprovider --tb=short`, a disposable
`--basetemp`, and JUnit output.

| Check | Observed result |
| --- | --- |
| Frozen candidate: current format + controller + complete Gate 3 persistence suites | **55 passed, 1 failed**. The sole failure is the unchanged baseline golden described below. Includes 16 format/service cases, 11 controller/journal cases, and 28 passing Gate 3 cases. |
| Controller, policies, settings/presets, and mixed review corrections | **34 passed**. |
| Final malformed journals and current controller recovery | **11 passed**. |
| History, incremental events, summary, and verification | **50 passed, 1 skipped**; skip requires an unavailable private owner roster. |
| Rewritten current line-zone/terrain/knowledge/area cold-load cases | **4 passed**. |
| Current targeting settings, menus, and invalid settings | **14 passed**. |
| Frontend focused Node suite | **105 passed, 1 skipped**; skip requires an existing private movement fixture. |
| Tabletop robustness harness | **8 scenarios passed**. |
| Full player-text suite plus related history transition regression | **12 passed**. |
| CI contract unittest suite | **14 passed**. |
| CI JSON/schema validation | **747 JSON files parsed, 113 schema files checked; PASS**. |
| CI JavaScript syntax check, changed entry-script checks, Python compileall, and diff whitespace | **PASS**. |
| Broader service/path/cache/architecture regression batch | **156 passed**, 11 dependency deprecation warnings, in 662.32 seconds. |
| Full frozen-candidate pytest collection | **25,724 tests collected**, exit 0, in 225.43 seconds. Collection only; this entire test grid was not executed. |
| Six stock AI captures against exact `main` | **6/6 identical**, with cold load, verification, and replay passing on both sides. All 4,184 candidate APP files matched the frozen Git tree before and after the run. |

Results overlap across focused commands and are not a single aggregate test
count. Existing dependency deprecation warnings are recorded in the console
evidence. Full product/native platform acceptance is not claimed.

The final stock run uses the existing three-round capture limit and compares
all retained legal candidate IDs/labels, committed event and roll payloads,
and final cold-loaded state. The existing harness normalizes only the final
state's generated match ID. No extra normalization or gameplay changes were
introduced for this comparison.

| Stock seed | Decisions | Legal candidate entries | Events | Rolls | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| `LOCK5-A` | 67 | 5,950 | 266 | 29 | Identical |
| `LOCK5-B` | 66 | 5,609 | 258 | 26 | Identical |
| `LOCK5-C` | 66 | 5,399 | 306 | 42 | Identical |
| `GATE4-TEST` | 56 | 5,027 | 244 | 37 | Identical |
| `GATE4-AN-1` | 56 | 6,843 | 229 | 39 | Identical |
| `GATE4-LEE` | 55 | 6,682 | 256 | 51 | Identical |
| **Total per version** | **366** | **35,510** | **1,559** | **224** | **6/6** |

The complete comparison payload has the same SHA-256 on both sides:
`6d04e3b500f8184b0398e19163be1cee519baf20aebe66c44fb050a075a2825d`.
The first candidate capture was superseded after source receipts detected an
edit during that run. The reported final result comes from the separately
frozen checkout, with no source drift.

Recorded evidence:

- [Actual console output and excerpts](evidence/P20261010-06/verification-results.txt).
- [Final comparison result](evidence/P20261010-06/stock-comparison.json).
- [Stock commands, source receipts, per-case counts, and hashes](evidence/P20261010-06/stock-evidence.json).
- [Exact-main publication-check summary](evidence/P20261010-06/source-verification-main-summary.json).
- [Frozen implementation line counts](evidence/P20261010-06/removal-counts.json).

### Baseline failures kept visible

1. `test_persistent_retained_fight_replays_exact_gate2_mechanics` fails on both
   untouched exact `main` and this candidate at the same unchanged event golden.
   Expected: `eebe661c635a721c59e617f3db9c2fef5d1d82f485b7f66453ea09a53de4f6f4`.
   Actual on both: `9573fe8d61899cac0457ded477900dae839f21320d687ee36a8b87f9d1990392`.
   The test and its gameplay assertion were retained; the expected hash was not
   changed to make this job pass.
2. `ci/verify_source.py` returns `PRODUCT_FAILURE` on a pristine detached
   exact-main checkout. The accepted publication inventory describes **914
   files / 181,795,302 bytes**, while main contains **4,195 files / 365,420,644
   bytes**. It reports **2 missing**, **3,283 extra**, and **172 hash mismatches**;
   the inventory's own commitment is valid. The two missing names are
   `factory_authoring/immortal_art_controller.py` and
   `tests/test_immortal_art_controller.py`. This independent publication check
   and its inventory were not altered. CI tiers stop at that source gate, so a
   green complete CI tier cannot be claimed.

## Commands for the reviewer

Use a separate checkout and disposable test data. Do not replace or restart
the live port-8765 application to perform these checks.

```bash
git fetch origin
git worktree add --detach .p06-review/source origin/pro/P20261010-06
cd .p06-review/source
python3.12 -m venv .venv
.venv/bin/python -m pip install -r APP/requirements/requirements-dev.txt
mkdir -p .review-evidence
cd APP
../.venv/bin/python -m pytest -q -p no:cacheprovider --tb=short \
  --basetemp=../.review-evidence/pytest \
  --junitxml=../.review-evidence/persistence.xml \
  tests/test_saved_fight_format.py tests/test_controller_persistence_current.py \
  tests/test_combat_gate3_persistence.py tests/test_combat_gate4_controller.py \
  tests/test_sol157_presets.py
```

The retained Gate 3 golden failure above is expected until a separately
reviewed baseline correction. Do not silently update or skip it.

From the review checkout's root, run the UI regressions:

```bash
node --test APP/tests/saved_fight_unavailable.test.mjs \
  APP/tests/tabletop_sheet_turn_refusal.test.mjs \
  APP/tests/movement_playback_ui.test.mjs APP/static/tabletop/tabletop.test.mjs \
  APP/tests/setup_models.test.mjs APP/tests/tabletop_target_selection.test.mjs
node APP/tests/tabletop_robustness.cjs
.venv/bin/python -m unittest discover -s ci/tests -v
```

For the six stock comparison, add a separate baseline checkout and use new
data directories each time:

```bash
git worktree add --detach ../base 10a610670f31acafa4a00a259b2a40b7131a5ecc
(cd ../base/APP && ../../source/.venv/bin/python \
  tests/paid_relocation_compat_capture.py stock \
  --data ../../source/.review-evidence/base-stock \
  --output ../../source/.review-evidence/base-stock.json)
(cd APP && ../.venv/bin/python tests/paid_relocation_compat_capture.py stock \
  --data ../.review-evidence/head-stock --output ../.review-evidence/head-stock.json)
(cd APP && ../.venv/bin/python tests/paid_relocation_compat_capture.py compare \
  --left ../.review-evidence/base-stock.json \
  --right ../.review-evidence/head-stock.json \
  --output ../.review-evidence/stock-comparison.json)
```

Expect all six recipes to match, including every legal candidate ID/label,
all committed events and rolls, and the final cold-loaded state. Only the final
state's generated match ID is normalized by the unchanged harness contract.

### Owner-machine UI acceptance still required

Use disposable data/security directories outside Git, a short scratch path,
and a spare loopback port, following `APP/packaging/linux/README_OMARCHY.md`. The existing source
launcher supports these commands from the review checkout:

```bash
P06_REVIEW_DATA="$(mktemp -d /var/tmp/p06-data-XXXXXX)"
P06_REVIEW_TMP="$(mktemp -d /var/tmp/p06-tmp-XXXXXX)"
TIANXIA_FOUNDRY_DATA="$P06_REVIEW_DATA" \
TIANXIA_FOUNDRY_SECURITY_DIR="$P06_REVIEW_DATA/security" \
TIANXIA_SCRATCH_TMPDIR="$P06_REVIEW_TMP" \
TIANXIA_FACTORY_PORT=8876 ./APP/packaging/linux/run-factory.sh --open-browser
```

1. Create a current fight, commit a turn, close/reopen it, and run its existing
   replay/verify controls. Check the original combat screen as well as tabletop.
2. Use a disposable synthetic unsupported save or a copy of an old save in
   that test data root. Opening must show the clear message. Keep/Escape must
   retain it; only an explicit Delete must remove it.
3. Leave a fighter sheet popout and a seat/log/summary dialog open while a test
   save is rejected. Its stale actions must disconnect and late polling or
   history responses must not restore the closed fight.
4. Confirm malformed saves stay listed with a usable logical ID and can be
   deleted without first loading them.

No live save, character, owner data root, model endpoint, or lead workspace was
used by the verification. Native Omarchy/Windows rendering, the owner's private
roster/movement fixtures, and a real owner-machine restart remain reviewer
acceptance work. No paid model calls were needed.
