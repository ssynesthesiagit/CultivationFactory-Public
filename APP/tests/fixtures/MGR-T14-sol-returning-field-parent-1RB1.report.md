PASS

Verdict: MERGE. Commit `7f121492` merges `main` at `959d337e` into `auto2/mgr-t14-sol-returning-field-parent-1`; no push was made.

Conflicts -> resolution: `APP/authority/Tianxia_Typed_Mechanics_Authority_R1.json` and `docs/plans/TYPED_MECHANICS_COVERAGE_R1.md` were the only conflicts. Kept `main`'s generated versions, then rebuilt both with `APP/tools/build_typed_mechanics_authority.py` using the project virtualenv. The builder reported 10 “reviewed twice” warnings for unrelated records; it reported none for Returning Field. Peer notes #5082 and #5087 informed generated-file and settle-order checks.

Root cause: A qualifying save success could generate Spirit-Source Dew before its enclosing compound intent had finished resolving. A later save in that same intent could then spend the new Dew; generation now waits until `intent_settled`, after all events in the intent have committed.

Files changed: the merge commit brings in `main`'s changes and retains this branch's Returning Field implementation. Conflict resolution regenerated the typed authority JSON and coverage document; the merge also incorporates the branch's Returning Field plug-in, general combat seams, reviewed typed record, and table-level regressions.

Tests: the corrected HeavyQ focused eight-file chunk finished **180 passed, 1 failed**; the failure was `test_real_compiled_pressure_success_and_ai_owner_decision[Curse Word]`, which could not reload a missing temporary match directory. The required four-file option-listing chunk finished **62 failed, 74 passed**, with inherited missing-option/fixture failures; six stock replays finished **6 passed**. See logs below; these outcomes replace the earlier pending status.
- No tests ran: `/var/tmp/auto-audit/fix/MGR-T14-sol-returning-field-parent-1-evidence/merge-conflict/options-wrong-cwd.log`, `/var/tmp/auto-audit/fix/MGR-T14-sol-returning-field-parent-1-evidence/merge-conflict/core.log`, `/var/tmp/auto-audit/fix/MGR-T14-sol-returning-field-parent-1-evidence/merge-conflict/stock.log` (launcher used the wrong cwd).

Queued inputs and basetemp paths: `/var/tmp/mgr-t14-returning-field-core-tests.txt` -> `/var/tmp/mgr-t14-returning-field-1RB1-core-pytest`; `/var/tmp/mgr-t14-returning-field-options-tests.txt` -> `/var/tmp/mgr-t14-returning-field-1RB1-options-pytest`; `/var/tmp/mgr-t14-returning-field-stock-tests.txt` -> `/var/tmp/mgr-t14-returning-field-1RB1-stock-pytest`.

Checklist

1. OK — Returning Field behavior is in its plug-in and reviewed typed data; core edits are shared integration seams.
2. OK — no runtime patching of engine classes or functions.
3. OK — hooks are inert without the owned field; covered by the unowned-field regression.
4. OK — one Returning Field implementation exists in `combat/ext/` and reviewed data.
5. OK — no plug-in reaches into another plug-in's private state.
6. OK — extension hooks and arguments are documented in `combat/ext/__init__.py`.
7. OK — regressions exercise table activation, settlement, persistence reload, choice order, and the minute clock.
8. OK — duration follows the native minute clock and expiry; `tests/test_expiry_names.py` is in the focused chunk.
9. OK — player-owned generation and ally choices are prompted after the event; AI decisions are automatic.
10. OK — no valid tests were weakened or deleted.
11. OK — generated authority was rebuilt; no Returning Field “reviewed twice” warning. Ten unrelated warnings were emitted by the builder.
12. PENDING — shared engine changes require six stock replays; HeavyQ log listed above.
12b. PENDING — typed executor/extension hook changes require the four option-listing files; HeavyQ log listed above.
13. Fixed in the follow-up: generation-triggered ally prompts now say “you generated Spirit-Source Dew”; a table regression asserts generation/spend trigger wording.
14. OK — tests use local fixtures; no live model-server calls were added.
15. OK — no legal combat options are truncated or hidden by this change.

WHOLE RECORD COMPLETE: no — missing: Backlash and spiritual-exhaustion producer effects (foundation.origin_spirit_body_v0_2B.perfected_origin_spirit_returning_field); initiating-side Cultivation Check resistance credit (foundation.origin_spirit_body_v0_2B.perfected_origin_spirit_returning_field); campaign once-per-long-rest enforcement beyond the fight-use counter (foundation.origin_spirit_body_v0_2B.perfected_origin_spirit_returning_field)

Uncertainty: focused/options outcomes above include failures unrelated to the Returning Field changes; public CI availability and attribution of those inherited failures were not re-evaluated. The original stock replay run passed. Main-supplied CLARITY5 sample/report artifacts had trailing whitespace noted by the earlier merge check.
