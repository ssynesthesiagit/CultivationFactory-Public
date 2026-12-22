# NEXT16 — one sweep for "setup action is not offered", plus NEXT15's leftovers

Owner rule (verbatim): "we need to be fixing things at the root of causes ok? we cant just keep building layers of complication. we need to refactor but we should still make it as simple as needed."

Branch `cloud/next16-batch` from `origin/cloud/next15-batch` (2ead22358). No PR. No production code changed. Read NEXT15's and NEXT10's reports first.

## A. The sweep

**Root cause (one):** `combat/primary_intents.py` `allows_primary` (ad49b65fd, 2026-10-13) offers an economy-NONE action only when `parameters['free_primary'] is True`. Tests build scenario rows (conditions to set, damage to roll, an attack to repeat) inline and drive them through `candidate()`; every row that forgot the flag gets `PARENT_OPTION` from `action_legality.query` and fails with `AssertionError: <setup name>`.

**How many builders:** a static scan of `APP/tests` found 67 test files that append rows to `action_catalog` with an economy of NONE and no `free_primary` anywhere in the file, plus ~100 inline `free_primary` declarations already in ~70 files. A deny-log plug-in (`allows_primary` wrapper, not committed) run over those files showed real denials of test-built rows in a2_the_hidden_eye, a11_sight_guards, barrage, blood, chains, dreams, group_traditions_5, hunger, imbuement, qiweaving, sword, weapons and others.

**The shared helper (commit 045ce6873): `tests/fixture_actions.py`**
- `declare_free(row)` — marks a dict or `ActionDefinition` as a declared free activation; a row with an economy is left alone.
- `free_setup_action(...)` — builds a typed economy-NONE setup row, declared free.
- `apply_transform(bundles, transform)` — runs a fixture's `bundle_transform` and declares economy-NONE rows added to original bundles; replacement bundles are untouched because they may contain compiled rows. A row that states `free_primary` itself, True or False, keeps its answer. Wired into the four shared fixtures: `worker2_support.fixture` (imported by 336 test files), `r1i_service_support.fixture` (138), `auto8f1_table_support`, `h48_table_support`. This is the root: a new scenario written through these fixtures cannot forget the flag.
- Builders that append rows outside a transform were migrated mechanically to `declare_free` (hunt28_support, hunt31_support and 40 test files); NEXT15's inline flags (warleader, treasure enchantments, water, sand palm, jester, auto94) now use the helper. A migrated file was kept only where its failure count dropped; six files that did not improve were reverted (c16_forest_choices, c16_root_feed_choices, riders_c16, riders_lane10, sph_barrage_r1, sph_ice_r1 — they fail for other causes).
- Not converted: the ~100 existing inline `free_primary` declarations that already work.
- Touching NEXT10/NEXT11 files: `worker2_support.py` and `r1i_service_support.py` each changed by exactly one call (`bundle_transform(bundles)` → `apply_transform(bundles, bundle_transform)`) plus an import. No other change in `fixed_controller.py`, `hunt12_support.py`, Smoke Veil, sol190, auto28/29/99/106, forging, node harness, p4, sol176 or r4 files. `hunt28_support.py` and `hunt31_support.py` got one `declare_free` call each. These small edits may need a trivial merge with NEXT11.

### Families (all target ids pass; whole-file results)
| Signature | ids | file result |
|---|---|---|
| Conceal (8) + Scenario Damage (8) | 16/16 | test_a2_the_hidden_eye_second_pass `5 failed, 27 passed, 2 warnings in 606.09s (0:10:06)` |
| Deafen (8) | 8/8 | test_a2_warleader_second_pass `33 passed, 2 warnings in 863.98s (0:14:23)` |
| Prepare Spill (8) | 8/8 | test_auto132_verdant `11 passed, 2 warnings in 173.30s (0:02:53)` |
| Test granted departure (7) | 7/7 | test_a2_source_pin `7 failed, 17 passed, 2 warnings in 553.45s (0:09:13)` |
| Prepare consumable test (7) | 7/7 | test_a2_treasure_consumables `54 passed, 2 warnings in 373.62s (0:06:13)` |
| Test hold (7) | 7/7 | test_a2_wrestling `18 passed, 2 warnings in 252.17s (0:04:12)` |
| Ward test save (6) | 6/6 | test_a2_qi_subpaths_10 `55 passed, 2 warnings in 921.60s (0:15:21)` |

Total 59 of 59 target ids pass. `tests/test_architecture_guards.py`: `54 passed, 2 warnings in 187.53s (0:03:07)`.

Other files fixed by the same sweep (whole-file, before → after): a11_sight_guards 21 failed → `28 passed`; a2_barrage_transactions 2 → `10 passed`; a2_blood_court → `11 passed`; a2_blood_fix_round → `14 passed`; a2_blood_healing_compatibility 7 → `10 passed`; a2_imbuement_fix → `11 passed`; a2_group_traditions_5 15 → `22 passed`; a2_hunger 11 → `20 passed`; a2_hunger_second_pass 25 → `1 failed, 24 passed`; auto102_magma → pass; auto104 22 → 9; auto135_wrestling → pass; hunt24_reduction → pass; hunt31_burden → pass; mmx97f1 → pass; pressure_points_cascade → pass; r5i_integration 12 → pass; riders_c8_recovery → pass; solfsol117r6 → pass; (plus partial: stars_second_pass 9→8, auto62 17→15, auto92 9→8, c2_review 7→5, solfauto130 3→1, solf117r4 5→4, weapons_second_pass 3→1).

Regression check of the central change on files that use the four shared fixtures (28 files sampled, whole): every file that failed also fails identically on the NEXT15 base (athletics_r9 1, auto120_life 5, auto138_ink 2, auto7_source_aspect 3, gather_current_vectors 2, general_rider_limits 4, hunt48_lane32 1, hunt48_sol32 2); the others pass. This sample did not include `test_a2_foundations3.py`; review subsequently found that its explicit parent-only fixture was incorrectly declared free, and that replacement bundles could have compiled rows changed. Both were corrected in the fix round; the earlier sample does not establish that no passing test turned red.

### Other causes (still failing; not the missing flag; the ids that remain in the 7 families' files)
- test_a2_the_hidden_eye_second_pass ×5 (wind_reader ×3, folklorist ×2): `StopIteration` at :248 and wrong weather-disadvantage modes (`'NORMAL' == 'ADVANTAGE'`), real contract drift in the Hidden Eye rows.
- test_a2_source_pin ×7 (`test_foe_teleporting...` ×2, `test_no_pin_no_save`, `test_manual_owner_chooses_enemy...` ×4): `AssertionError: Empty Step` — the teleport talent's own row at a chosen square (`at=OUT`) is now a lazy placement picker (0b7a87b01), not an exact-cell option; same fix as sol176 (act on the picker row and answer `choice:needle.teleport_destination`).
- test_a2_barrage_fix_round3 ×2, test_a2_chains_fifth_pass ×3, test_a2_qiweaving_service ×13: `StopIteration` (composed/lazy menu rows, same family as p4/sol176); a2_group_body_subpaths_4 ×2 (`assert False` on an Asura aftermath event); a2_sword_fix_round ×2 (`{'resource:core.qi': 98} != {...: 100}`, a resource count); a2_hunger_second_pass ×1 (`assert 0 == 1`); a2_weapons_second_pass ×1 (`IndexError`).

## B. NEXT15 leftovers (commit 2ccc77dac)
- **test_auto38_water ×2** (wave_burst): not the soak row (that already declared the flag). 244b8d237 (2026-10-14) adds `chosen_harmful_recipients` and per-payload `harmful_payload_scopes` (keyed by content hash) to the compiled area, so the full-dict equality was stale. The expectation states the added field and checks the scopes' values. `16 passed, 2 warnings in 343.73s (0:05:43)`.
- **test_auto134_water_pull::huge_target** ("footprint position invariant"): a Huge body fills 3×3 squares from its anchor; at (6,2)/(4,1) the footprint lies on the first pillar or the north wall, so the match could not be created. The test now uses (2,1) → (2,3). `test_auto134_water_pull`: `9 passed, 2 warnings in 147.23s (0:02:27)`.
- **test_a2_water::still_surface[True-False]** ("assert True is not True"): Ink Lash always asks its damage type first (`choice:needle.ink_lash_damage`; printed "Choose the damage type when you attack"), so the first prompt was not the Still Surface question. The test answers it and asserts on the Still Surface prompt; the Marked Origin rule is unchanged (origin inside the Basin: no prompt).
- **test_a2_water::lash_preserves_remaining_printed_extra_attacks**: all rest-of-the-Attack rows are in the catalog (combat/ext/special_attacks.py:85-112, sealed free), but only reachable ones are offered; the foe is 15 ft away, so the 5-ft-reach "Unarmed Strike (rest…)" is correctly refused (`TARGET_RANGE`). The test took the first catalog row; it now takes the first row legal against the foe.
- **Result:** test_a2_water `29 passed, 2 warnings in 566.69s (0:09:26)`.

## Test justification
- `tests/fixture_actions.py` / `apply_transform`: if the check disappeared, any new scenario test written through the shared fixtures would fail at the menu lookup with the setup row's name and look like a game bug; no other check covers the flag convention except each test failing on its own; it runs on every change because the shared fixtures sit under hundreds of table tests.
- Rewritten test expectations (water leftovers) keep every assertion's intent and change only what the producer now emits (damage prompt first, 3×3 body, extra area fields, reach-gated rows).

## Deferred to batch/sweep
- The Other causes above; the ~40 candidate files not individually migrated because they passed or fail for other reasons; full suite; Node 20/26.2.0.
