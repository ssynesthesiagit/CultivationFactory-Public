# NEXT11 report

Owner standing rule: "we need to be fixing things at the root of causes ok? we cant just keep building layers of complication. we need to refactor but we should still make it as simple as needed."

Branch cloud/next11-batch, from origin/main 6b9705c2c. One commit per family. No production behaviour changed except family C's single-source constant (same text).

| Family | Root cause (file:line) | Introduced by | Fix | Target ids passing |
|---|---|---|---|---|
| A (23) | tests/test_auto43r1f1_smoke_table.py:96-103 `_veil_candidate` wanted a per-square option; the table now offers one lazy "choose a square" picker (combat/placement_menu.py CHOICE) | 0b7a87b01 / 5da949374 (lazy placement menus) | helpers answer the picker with `aim=`, keep earlier answers on retry; sol182 passes aim | 22 / 23 |
| B (18) | combat/rules/arenas/Pillar_Arena.json `retired: true` hides it from `factory_arenas()` (combat/gate5_service.py:2748); sealed-fixture writers pass `include_retired=True` | 8c0878322 (policy), 9cbb9b7b9 (applied) | 4 call sites (auto106, auto29, auto99, tests/auto28_puppetry_support.py) | 18 / 18 |
| C (30) | tests/test_sol190_build_quality.py:44 asserted the level-step advice in the point-buy step; character_creation/creative_controller/linear_prompt.py:715-727 gives those steps concept-first guidance | 0b118d777 | `POINT_BUY_STEP_ADVICE` in character_creation/insight_build_policy.py is the one source; prompt and test use it | 30 / 30 |
| D (16) | character_creation/constructed_arts/forged_technique.py:506 rejects the fixture design (issues independent_rider_gates, stacked_gates) under the single-resolution rule | f4bf1c9fd | check is right; shared fixture design `VALID_STRIKE_CONCEPT` replaces the seed-drawn secondaries | 16 / 16 |

Family B also needed a second fix in the same files (test_auto28_second_pass.py, tests/auto28_puppetry_support.py): their NONE-economy setup actions ("Cause", "Prepare") were not sealed `free_primary` (ad49b65fd), same cause as NEXT10 family A.

## Pytest (whole files, this branch)
- tests/test_auto43r1f1_smoke_table.py + tests/test_sol182_smoke_edge.py: `2 failed, 23 passed, 2 warnings in 439.40s (0:07:19)`
- tests/test_auto106_cw2r1_beastmastery.py: `3 passed, 2 warnings in 81.46s (0:01:21)`
- tests/test_auto29_beastmastery.py: `3 passed, 2 warnings in 57.46s`
- tests/test_auto99_gathering.py: `22 passed, 2 warnings in 110.26s (0:01:50)`
- tests/test_auto28_second_pass.py: `2 failed, 20 passed, 2 warnings in 1614.45s (0:26:54)`
- tests/test_sol190_build_quality.py: `1 failed, 41 passed, 2 warnings in 50.80s`
- tests/test_sol186_insights_in_builds.py: `24 passed, 8 skipped, 2 warnings in 120.42s (0:02:00)`
- tests/test_constructed_forged_technique_bindings.py: `17 passed in 5.00s`; tests/test_constructed_forged_techniques.py: `25 passed, 2 warnings in 8.44s`
- tests/test_architecture_guards.py: `54 passed, 2 warnings in 237.32s (0:03:57)`

## Other causes (not target ids unless marked)
- (target, family A) tests/test_auto43r1f1_smoke_table.py::test_a_legacy_blacken_save_reloaded_from_disk_keeps_its_printed_reduction: hand-edits the sealed Typed_Character_Bundles.json; the loader refuses it (combat/gate3_storage.py:816, and MatchLock.json has its own canonical identity). Needs a legacy-save writer.
- tests/test_sol182_smoke_edge.py::test_the_three_earth_riders_name_the_ability_beneficiary_and_duration: rider text assertion (Deep Root Stance duration wording).
- tests/test_auto28_second_pass.py::test_one_bonus_action_moves_both_with_the_printed_budget[False|True]: StopIteration in a setup step.
- tests/test_sol190_build_quality.py::test_model_service_recommendation_and_owner_lock_persist_after_reload[None]: `assert 12 == 8` on the recommended STR/WIS split.

## Test justification
No new test was added (no production fix needing a regression test). Rewritten helpers and the shared fixture design:
- What could go wrong if the check disappeared? Family A/B: a player's Second Veil question, the table's persisted picker and the saved-arena path would stop being exercised end to end. Family C: the point-buy prompt could lose its 27-point / 8-15 / owner-lock guidance unnoticed. Family D: the forging payoff rule would lose its only passing-design construction test (and the bindings tests their only valid design).
- Does another check already catch it? Partly: test_sol186 covers the level-step advice, test_constructed_forged_techniques covers the rule's refusals; none builds the accepted design or drives the table picker.
- Why every change? They are fast fixtures over code that other batches edit daily (placement menus, arenas, prompts, forging); a scheduled sweep is how these went red unnoticed.

## Deferred to batch/sweep
The rest of the suite (only the families' files, test_sol186, and the architecture guards were run). The NEXT10 object-damage fix (death_decay) was not part of this batch.
