# CLOUDMR-WALLFACE: loslines3 still demanded zero client/engine fog difference

## Cluster (21 ids, tests/test_loslines3.py)
test_builtin_client_fog_matches_engine_every_cell[18 built-in maps], test_finite_subcell_plant_airborne_fog_matches_engine[2, 8, 16].
Failure: `assert not [(3, 3), (8, 5), (5, 9)]` — every listed cell is a solid (BLOCKED) wall/trunk cell.

## Root cause
a9c5bebe1 (2026-10-21, merge of fix/mainred-misc-7, MAINREDMISC7F2; first-parent bisect acfaa01fb..6b9705c2c on the
mountain-pass id) made creature sight see a solid wall or object cell at its near face
(`APP/combat/sight_lines.py` `hit(..., near_endpoint=True)` now clips the occupied endpoint cell for every kind, not
only walk-through screens; tests/test_mainredmisc7f2_solid_wall_sight.py). The same change documented the client side as
a deliberate, single difference in `APP/static/tabletop/fog_polygon.js`: "the only cell the masks may disagree on is the
wall cell the viewer faces. Targeting stays engine-authoritative, and tests/test_loslines3f8.py pins that exact
difference." test_loslines3's every-cell comparisons were not updated to that contract.

## Fix
`tests/test_loslines3.py` gets one helper, `disagreements()`, that compares every cell exactly as before but leaves out
the documented case only (client dark, engine visible, cell solid). Any other mismatch still fails: a lit cell the
engine hides, a dark open cell, or a hidden cell behind the faced wall cell. Both every-cell tests use it. Production
unchanged.

Why not change the client instead: lighting a wall cell's interior in the fog mask is a rendering decision the
MAINREDMISC7F2 lane explicitly declined (fog_polygon.js header); changing it belongs to the owner, not to a test fix.

## Evidence
`cd APP && CF_ALLOW_DIRECT_TESTS=1 python -m pytest -q -p no:cacheprovider tests/test_loslines3.py tests/test_loslines3f8.py tests/test_mainredmisc7f2_solid_wall_sight.py`
- main 31adaf6f: test_loslines3 `21 failed, 13 passed`
- branch: `49 passed`
