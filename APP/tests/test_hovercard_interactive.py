"""The shared hover card, run on the real client modules.

The tooltip stays open while the pointer moves over it, so its box can be scrolled with the middle mouse button and things in it selected.

These are client-only modules, so they are exercised with `node --test` in a DOM double rather than in a browser
(no browser may be launched here). They are wired into pytest because a client regression that nothing runs is a
regression that comes back: the pre-merge review of MMX100 found the wheel test asserting only that the wheel was
cancelled, and nothing in the suite ever noticed.

  static/tabletop/hovercard.test.mjs    the card itself: scrolling, placement, the hover bridge, ids, closing
  tests/hovercard_board_dom.test.mjs     the map's use of it: a dismissed card stays dismissed, two cards, two ids
"""
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
# The board needs this shared drawing module even when the test map has no
# artwork. Declare the runtime asset explicitly so snapshots made by older
# exporters (which miss URL-suffixed transitive imports) remain runnable.
BOARD_RUNTIME_ASSETS = ("static/tabletop/art-kit.js",)


def _node_test(script: str, *, assets=()) -> None:
    for asset in assets:
        assert (APP / asset).is_file(), f"Missing board runtime asset: {asset}"
    result = subprocess.run(["node", "--test", "--test-reporter=tap", str(APP / script)], cwd=APP, capture_output=True, text=True)
    # The public CI collector retains the first error line. Keep the failed
    # Node case there as well as the full TAP context below it.
    failure = next((line.strip() for line in result.stdout.splitlines() if line.startswith("not ok ")),
                   result.stderr.strip().splitlines()[0] if result.stderr.strip() else "no TAP failure reported")
    # A module-load failure makes TAP's case name just the script path. Include
    # the cause too, so compact CI reports distinguish it from a DOM assertion.
    cause = next((line.strip() for line in result.stdout.splitlines()
                  if "Cannot find module" in line or "ERR_MODULE_NOT_FOUND" in line), "")
    if cause:
        failure += f"; {cause}"
    assert result.returncode == 0, f"{script} failed: {failure}\n{result.stdout[-6000:]}\n{result.stderr[-2000:]}"


def test_hover_card_scrolls_stays_put_and_owns_its_own_id():
    _node_test("static/tabletop/hovercard.test.mjs")


def test_map_card_dismissal_and_two_cards_in_one_document():
    _node_test("tests/hovercard_board_dom.test.mjs", assets=BOARD_RUNTIME_ASSETS)
