"""FD-16 guard: no player-visible action card may render with an empty body.

Owner feedback desk FD-16 reported a card titled "Break Chains of Qi" whose body was only
"Action / Range Self / Words used: Qi" -- a compiled button that had a name, an economy and a cost but no
words. The card body is resolved once, by combat/action_text.py: the row's own description, a plug-in's
button_description, the printed record its typed.source names, then the table's compiled evidence. A
button built with none of those renders empty, and nothing failed: the card kept its title and its cost
line, so the hole looked like a design choice.

A plug-in's button_description (or the printed record its typed.source names) is what gives those
buttons their own words. This test keeps the hole closed:

* every compiled button in the table's own card inventory must resolve a body;
* the inventory's unwritten ids are listed explicitly, and an entry that no longer renders empty fails
  (the allowlist may only shrink);
* a body made only of the shared "This button picks: X." filler is not a body;

The inventory compiles one synthetic character that owns every typed record (the same authoring tool the
lane used: tools/empty_card_inventory.py): the authoritative full sheet. Every guard in this file reads
that one compile. The compile takes minutes, so this file is marked slow.
"""
from __future__ import annotations

import pytest

from tools.empty_card_inventory import inventory


# The one full-sheet compile below takes minutes; this file runs nightly only.
pytestmark = pytest.mark.slow


# Cards whose body is still unwritten. FD-16 wrote every one the inventory found, so this set is empty:
# adding an id here is a promise to write it, and the second test fails until the entry is removed.
UNWRITTEN: frozenset[str] = frozenset()

# Bodies that carry no information about the button: the shared picker sentence with no rule behind it.
PICKER_ONLY = "This button picks:"


def _tail(identifier: str) -> str:
    """A compiled button id -> its own name, without the synthetic character's hash."""
    return identifier.split(".", 2)[-1]


def _picker_only(body: str) -> bool:
    """A body that stops at the picker sentence: "This button picks: X." with no rule behind it.

    A picker followed by the owning feature's printed rule (a "####" heading and its text) is a real body,
    so the whole body is judged rather than its first line.
    """
    text = " ".join(body.split())
    if not text.startswith(PICKER_ONLY) or "####" in body:
        return False
    rest = text[len(PICKER_ONLY):].strip()
    return rest.endswith(".") and rest.count(".") <= 1


@pytest.fixture(scope="module")
def full_cards() -> list[dict]:
    """The one authoritative sheet: a single synthetic character owning every typed record, compiled once.

    Every guard in this file reads this one compile. If the sheet cannot compile, the inventory raises
    and the tests fail instead of checking a partial inventory.
    """
    return inventory()


def _empty(cards: list[dict]) -> set[str]:
    return {_tail(row["id"]) for row in cards if row["body_origin"] == "none"}


def test_no_player_visible_card_renders_empty(full_cards):
    empty = _empty(full_cards)
    new = sorted(empty - UNWRITTEN)
    assert new == [], (
        "these action cards render with no body; write their text in the plug-in that builds them "
        "instead of leaving the title and cost alone: " + ", ".join(new))


def test_unwritten_allowlist_only_shrinks(full_cards):
    empty = _empty(full_cards)
    stale = sorted(UNWRITTEN - empty)
    assert stale == [], ("these ids are listed as unwritten but now render a body; delete them from "
                         "UNWRITTEN: " + ", ".join(stale))


def test_full_sheet_has_no_empty_card(full_cards):
    """The blocking check: the whole sheet, compiled once."""
    empty = _empty(full_cards)
    new = sorted(empty - UNWRITTEN)
    assert new == [], (
        "these action cards render with no body on the full sheet; write their text in the plug-in "
        "that builds them: " + ", ".join(new))


def test_full_sheet_has_no_picker_only_card(full_cards):
    thin = sorted(_tail(row["id"]) for row in full_cards
                  if row["body_origin"] != "none" and _picker_only(row["body"]))
    assert thin == [], ("these full-sheet cards only say which option they pick, with no rule behind it: "
                        + ", ".join(thin))


def test_no_card_body_is_only_the_picker_sentence(full_cards):
    thin = sorted(_tail(row["id"]) for row in full_cards
                  if row["body_origin"] != "none" and _picker_only(row["body"]))
    assert thin == [], "these cards only say which option they pick, with no rule behind it: " + ", ".join(thin)
