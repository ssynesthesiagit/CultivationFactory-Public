# CLOUDMR-SHADOWLIGHT: Shadow Step tests on a Bright map after Shadowed Spaces were enforced

## Failing ids (5)
- tests/test_riders_lane10.py::test_shadowless_reversal_slips_out_of_a_hit_and_leaves_a_snaring_silhouette (`assert (9 == 0)`: the step never happens, so the hit lands)
- tests/test_riders_lane10.py::test_shadow_exchange_teleports_the_struck_creature_out_of_reach (`assert (9 == 0)`)
- tests/test_riders_lane10.py::test_two_shadows_crossing_brings_an_adjacent_ally_along (`assert []`)
- tests/test_riders_lane10.py::test_long_shadow_steps_your_full_speed (`assert []`)
- tests/test_riders_lane10.py::test_shadow_sovereign_steps_sixty_feet_once_a_turn_without_cp_and_marks_with_a_missed_fang (no "Shadow Step (Shadow-Sovereign, 60 feet)" candidate)

## Root cause
- `APP/combat/ext/shadowed_space.py` (whole module): Shadow Step's squares, and the Shadow Exchange and Shadowless
  Reversal landings, must be Shadowed Spaces. A Shadowed Space is an anchor, a square in Dim Light or Darkness, or a
  Cast Shadow. An absent ambient level counts as Bright, so an engine-only fixture with no `battlefield_document` has
  no Shadowed Spaces, and Shadow Step offers no squares.
- Causing commit: eecef2cb9 (2026-10-31, "Merge branch 'auto2/mmx-auto-shadow-1'"). First bad on main by first-parent
  bisect from good c0e36056c, using test_long_shadow_steps_your_full_speed.
- That merge already updated its own travel fixtures the same way. 5e5c52cce, "Fix shadow travel regression fixtures
  after lighting enforcement", sets `engine.battlefield_document = {"tabletop": {"ambient": {"level": "dim"}}}` in
  test_r10_fixup.py, and test_a2_shadow.py uses `arena_edit=dim_arena`. tests/test_riders_lane10.py was missed.

## Fix
Test-only. A small `_dim(engine)` helper in tests/test_riders_lane10.py gives the engine a Dim ambient map, using the
same document the merge used. It is applied only to the five Shadow Step tests: `_slip_duel` (Shadowless Reversal and
Shadow Exchange), Two Shadows Crossing, Long Shadow and Shadow-Sovereign. Other Shadow tests in the file, such as
Shadow Ward and anchors, stay on the default Bright map, so they keep testing light-independent behaviour.

Rules justification: Shadow Step teleports between Shadowed Spaces. Each of these tests is about a rider on the step
(distance, companion, escape, CP-free sovereign step), not about lighting. A Dim map satisfies the printed prerequisite
at both ends, so each test exercises the ability it names.

## Before / after
Command (from APP/): `CF_ALLOW_DIRECT_TESTS=1 python -m pytest -q -p no:cacheprovider tests/test_riders_lane10.py --basetemp=...`
- main 31adaf6fe: 11 failed, 152 passed
- branch:         6 failed, 157 passed. The remaining 6 are other causes (Face Strike and Bleed Air on Utilize/Medicine
  ends, Gentle Dawn suppress fear, and three Ten Thousand Rebounds ask/arming tests).

## What the changed tests catch
With shadow present, they again check that Shadowless Reversal and Shadow Exchange move the creature out of reach so
the hit misses, that Two Shadows Crossing brings the ally, that Long Shadow reaches past half speed, and that the
Sovereign's 60-foot step costs no CP and Shadow Fang marks on a miss. Before this fix, none of these tests could get
past "no Shadow Step on offer".
