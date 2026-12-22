LANE COMPLETE

# A2 Spirit Companions third pass

Branch: `auto2/spirit-companions-third-pass`  
Base: `5044b588819f4446ec38a1006b5ea5315da570ac`  
Implementation commit before this report correction: `619c7a409`  
Worktree: `/var/tmp/auto-audit/wt-a2-spirit-companions-third-pass`  
Evidence: `/var/tmp/auto-audit/fix/A2SPIRITCOr3-evidence/`

## Coverage

The base main authority reports **62 mechanics: 3 FULL / 30 CORE / 29 RIDERS**. The final rebuilt authority reports **62 mechanics: 4 FULL / 29 CORE / 29 RIDERS**. Spirit Intercession is the single CORE-to-FULL promotion. Spirit Recall remains CORE_WITH_RIDERS because returning a spirit to its vessel, shrine, or hosted body still requires the GM. Overall coverage changes from FULL 1,101 / CORE 2,834 / RIDERS 1,007 to FULL 1,102 / CORE 2,833 / RIDERS 1,007.

## Automated

- **Spirit Recall:** The table resolves eligible owned bonded spirits, enforces the printed range and one-mile out-of-combat rule, respects conditions that prevent recall, and selects a legal square beside the owner. The retained reminder tells players that returning a spirit to its vessel, shrine, or hosted body requires the GM. The service regression verifies an AI recall after movement and cold reload, checks that only the owner's spirit moved, and validates mechanical replay. Recall is not claimed as FULL.
- **Spirit Intercession:** Existing `spirit_intercession` hooks enforce the owning-bond target, impose attack Disadvantage, and resolve the post-hit choice of CP or Bond Strain. Existing table tests cover the trigger, price, AI owner, reload, and replay.

No per-ability branch was added to a core engine file. The authority and coverage plan were rebuilt by `tools/build_typed_mechanics_authority.py` from reviewed source records.

## Remaining

The remaining **29 CORE and 29 RIDERS** are unchanged. Much of that content is social, downtime, crafting, covenant, or story authority, which may stay as text under the task scope. Combat riders still needing table judgment are largely dynamic Nature-dependent choices or intentionally flexible narrative outcomes. For example, Manifest Spirit Domain's suggested damage/healing pulses have no printed numeric value; spirit-type suppression and enhanced manifestation depend on the individual spirit; Avatar Hosting requires a chosen transformation and Nature Expression; and the Pact's strain reduction depends on whether a particular attack served the spirit's Nature. Encoding these as fixed engine results would invent mechanics or require ability-specific adjudication. These remain visible in the source text and are not claimed as automated.

The truth audit stays conservative at two `REAL_FULL` mechanics across the whole catalog. It reports 3,247 direct-action GM reminder lines after the change, down from 3,248 at base. This audit is separate from the builder's structural FULL/CORE/RIDERS counts.

## Verification

- Protected Pueue chunk recorded for the earlier lane run: **283 passed, 6 existing deprecation warnings**, including Spirit Companions service tests, architecture guards, and saved-fight compatibility. The prior final-wording edit had its two targeted regressions rerun (2 passed).
- Six stock AI capture replays rerun in this fix round through Pueue: **6/6 terminal and byte-identical** between base and head. Combined counts: 530 choices, 1,060 journal records, 2,340 events, and 374 rolls. No differences. Run: 166.24 seconds.
- `git diff --check` passed for the prior lane edits; this fix round changes reports only.
- No live Factory service or Polis corkboard steps were used, per task instructions. Codebase-memory graph tools were unavailable; report and evidence review was used for this documentation correction.

Commands, builder/truth output, raw captures, per-run data, hashes, and selection files from this fix round are retained under `/var/tmp/auto-audit/fix/A2SPIRITCOr3-evidence/`.

## Fix round (A2SPIRITCOr2)

Addressed the documentation finding from `A2SPIRITCOr2.review.md`.

- Corrected the main report's Aspect and catalog totals to the final state: 4 FULL / 29 CORE / 29 RIDERS; only Intercession is promoted. Recall remains CORE_WITH_RIDERS and keeps its manual destination reminder.
- Added the required thirteen-item checklist in `A2SPIRITCOr3.report.md`.
- Reran the six stock AI captures through the Pueue queue. All six base/head pairs were terminal and byte-identical; no differences required explanation.
- No production or test code changed because the finding concerned contradictory reporting, not gameplay behavior. No timeout occurred.
