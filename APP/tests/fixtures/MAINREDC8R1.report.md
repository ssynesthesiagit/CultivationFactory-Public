# MAINREDC8R1 report

Status: INVESTIGATION ONLY. No product or test change committed. Root cause NOT confirmed. No heavyq submission made.

## Failing ids
test_actual_maw_healing_restrictions_and_assignment_commit_reload with drum_denies, drum_halves, both_denied, both_halved, both_halved_decline (MANUAL and LOCAL_AUTO variants, 9 ids). Log: /var/tmp/auto-audit/ino-runs/c8review/main.log (9 failed / 76 passed at a0330b1f3d).

## Failure signatures (from log)
- drum_denies, both_denied (4 ids): tests/test_riders_c8_review.py:944 `[healing] = [HEALING_APPLIED with target ME]` finds 0 events.
- drum_halves, both_halved (4 ids): line 956 `len(saves)==1` finds 0 SAVE_ROLLED with reason ending :WIS for ME. Burial Drum save never rolled in the Maw heal.
- both_halved_decline MANUAL (1 id): line 951 `offered == surviving - paid` gives 11, expected 5. Drum halving not applied.

## Product path checked (main a0330b1f3d)
- Maw heal: combat/ext/halo_eater.py:338 -> life_state.heal_to -> typed_executor._reduced_healing -> stored_healing_reductions -> ext.reduce_amount("healing_received") (f825818308, 9-30) -> burial_drum in combat/ext/thrum_of_the_grave.py:256 (5f15370ada). The wiring looks correct by reading, so the hook is not obviously unreachable.
- Hypotheses not yet confirmed: (a) enemy loses Burial Drum concentration when the Maw damages it, before the heal; (b) RNG stream shifted by recent commits (test seed is fixed, and 9d93d69c2b changed seeds for sibling tests); (c) zone/footprint check fails; (d) stale expectation in the test.

## Commit history for the test
- 9d93d69c2b (10-01): edited test_riders_c8_review.py (benefit condition_data metadata on blessed ward). Did NOT touch the target test body.
- f825818308 (9-30): introduced the target test and the healing_received/healing_assigned reduce_amount seam.
- Regression commit not pinned. Heavy churn in combat/typed_executor.py and combat/ext/__init__.py since 10-01 was not narrowed per commit.

## Auto2 branch check
auto2/mgr-t14-sol-reserve-heaven-devouring-maw-body-swallow-hostile-power-1 (436e7db66b) does NOT contain main a0330b1f3d. Its test_riders_c8_review.py copy was not compared, so it is not verified as passing. Not used as a shortcut.

## Rules text
Not read. The rejected burial_drum strings in authority/typed_mechanics/model_proposals.jsonl are not printed text and were not used as evidence.

## Test justification
No test change was made. The failing assertions encode expected healing offer and Drum save behavior. Editing them without confirming the root would hide a possible product regression.

## Deferred to batch/sweep
- Run heavyq once: tests/test_riders_c8_review.py + tests/test_architecture_guards.py, with bisect of the test body against 9d93d69c2b and f825818308.
- Confirm concentration and RNG hypotheses via a traced single-scenario run.
- Read printed text for empty_heaven_maw and burial_drum from authority/typed_mechanics/rules_text.json.

## Checklist
- [x] Worktree on branch fix/mainred-c8r-1 at main a0330b1f3d
- [x] Failure signatures mapped to test lines
- [x] Maw -> Drum healing path traced by reading
- [x] Auto2 branch identified and checked for main ancestry
- [ ] Regressing commit pinned
- [ ] Auto2 branch test file compared
- [ ] Printed rules text read
- [ ] Product fix or stale-test correction decided
- [ ] heavyq run
- [ ] Verification evidence in fix/MAINREDC8R1-evidence/

WHOLE RECORD COMPLETE: no — missing: regressing commit pinned, root cause confirmed, product fix or test correction, heavyq verification, printed rules text read, auto2 branch test comparison.
