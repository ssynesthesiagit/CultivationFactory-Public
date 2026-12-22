LANE COMPLETE

# A2SPIRITCOr3 Fix Report

Review: `/var/tmp/auto-audit/fix/A2SPIRITCOr2.review.md`  
Branch: `auto2/spirit-companions-third-pass`  
Worktree: `/var/tmp/auto-audit/wt-a2-spirit-companions-third-pass`  
Commit: `36d6d004d`
Evidence: `/var/tmp/auto-audit/fix/A2SPIRITCOr3-evidence/`

## Finding fixed

The review found one documentation inconsistency. The main lane report claimed Spirit Recall and Intercession were both promoted, reported 5 FULL / 28 CORE, and linked to a checklist that did not exist. Corrected it to 4 FULL / 29 CORE / 29 RIDERS, with Intercession as the only promotion. Recall remains CORE_WITH_RIDERS and its manual destination reminder remains in place. Added this checklist.

No production or test code changed: there was no gameplay defect in this review round, so a gameplay regression would not have been relevant. The six stock AI capture comparisons were rerun as requested.

## Checklist

1. **OK.** Production changes remain reviewed typed data and rebuilt outputs; no core files or plug-in implementation changed in this fix round.
2. **OK.** No production runtime patching was introduced. Existing controller replacement remains test-only and restored in `finally`.
3. **OK.** No new global behavior. Recall acts on owned bonded spirits; Intercession gates on its feature and owning bond.
4. **OK.** No duplicate implementation or registration was introduced; no effect, action, or hook provider was added.
5. **OK.** No new imports or access to another plug-in's private functions or state.
6. **OK.** No new hook points requiring documentation.
7. **OK.** The Recall service regression commits movement, cold-loads, proves separation, then commits Recall and checks adjacency, a source-bound spirit event, unchanged nearby creatures, and replay. The reminder regression checks unsupported destinations stay disclosed. Existing Intercession tests cover eligibility, manual and AI turns, price/strain, cold reload, and replay. No new persistent state was introduced.
8. **OK.** No duration or expiry changes. Bond Strain deliberately persists until recovery; its integer counter and reload assertions remain in the Intercession tests.
9. **OK.** Recall's vessel, shrine, and hosted-body destinations remain explicitly manual. Existing Recall choices and Intercession consent/payment machinery remain intact.
10. **OK.** No valid test was deleted or weakened. This documentation-only fix changes no tests.
11. **OK.** The reviewed final authority SHA256 is `be683f5e461e010a7813e058866dededb086a60707de385d72716ea3e462f0d2`, matching the retained final builder log. Generated coverage agrees with the corrected counts.
12. **OK.** Reran all six final stock capture pairs in this fix round and compared their outputs. All were terminal and byte-identical; hashes and output receipts are in `stock-bytes/`.
13. **OK.** Recall's reminder explains the table behavior and which destinations require the GM in newcomer-readable language. No new displayed IDs or unexplained jargon were introduced.

## Verification and limits

The queued six-capture test passed in 166.24 seconds. All 6 base/head pairs were byte-identical and terminal; aggregate counts were 530 choices, 1,060 journal records, 2,340 events, and 374 rolls. No replay differences occurred. The previous lane's retained evidence records the builder, 284-test validation, and targeted regressions; this fix round reran the six captures and made report-only changes. No timeout occurred. No live Factory service or Polis corkboard was used. The codebase-memory graph MCP was not available in this environment.
