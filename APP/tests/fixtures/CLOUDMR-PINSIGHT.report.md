# CLOUDMR-PINSIGHT: tests aimed past Pillar Arena pillars that now block sight

## Cluster (7 ids, tests/test_a2_source_pin.py)
test_foe_teleporting_out_of_the_pin_makes_its_constitution_save_first[failed-save/passed-save], test_no_pin_no_save,
test_manual_owner_chooses_enemy_on_player_and_ai_turns[4 params]. Failure: `worker2_support.py:187 candidate ... AssertionError: Empty Step`
(no Empty Step candidate to (5, 3)).

Same cause, second commit: tests/test_auto120_life.py (5 ids: test_life_seal_reach_reaches_a_sealed_ally_at_range and
the four test_life_seal_reach_* permission tests) put the ally at (10, 10), 35 feet from the owner on (3, 6); the line
now crosses pillar-3's square (7, 9), so "Seal ally" was not offered. The ally stands on (10, 8): still 35 feet away,
still beyond touch, in sight. `pytest tests/test_auto120_life.py`: main 5 failed → branch `22 passed`.

Pillar Arena's pillars are listed square by square in the map's `cells.blocked`
(e.g. pillar-1 → (6,3), (6,4), (7,3), (7,4)); since the los-lines work, creature sight uses those squares, where it
previously used the drawn circle only.

## Root cause
acfaa01fb (2026-10-20, merge carrying fix/los-lines, e.g. eb73fb2bf "Preserve obscuring footprints and rebase approved
sight replay controls"; first-parent bisect eb79cee62..83cf6684f matching this error). Empty Step teleports to "an
unoccupied space you can see"; with the sight-line work, Pillar Arena's first pillar (a circle at (7, 4) that "blocks
sight and movement", combat/maps/builtin-pillar-arena.json) blocks sight from the foe on (6, 6) to (5, 3). The legal
Empty Step squares from (6, 6) now omit (5, 3)…(9, 3) behind the pillar. Owner/other-position tests in the same file
still reach (5, 3) from where they stand and pass on main.

## Fix
Main's sight is the reviewed behaviour (los-lines lane). The three foe-on-centre tests use the mirror square (5, 9):
equally three squares from the Pin's centre, outside its 10-foot radius and inside Empty Step's 20 feet, with clear
sight. `FOE_OUT`/`FOE_TO_OUT` hold that square; all assertions are unchanged apart from the square's name.

## Evidence
`cd APP && CF_ALLOW_DIRECT_TESTS=1 python -m pytest -q -p no:cacheprovider tests/test_a2_source_pin.py`
- main 31adaf6f: 7 failed
- branch: `24 passed`
