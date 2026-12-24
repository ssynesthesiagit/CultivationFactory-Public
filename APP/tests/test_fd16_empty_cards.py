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
* a body made only of the shared "This button picks: X." filler is not a body;

The inventory (tools/empty_card_inventory.py) compiles synthetic characters that together own every typed
record, a few hundred records each. Every guard in this file reads that one inventory.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from combat.action_text import _outcome
from tools.empty_card_inventory import inventory


pytestmark = pytest.mark.slow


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


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def full_cards() -> list[dict]:
    """The cards of every typed record. A record that cannot compile raises here and fails the tests."""
    return inventory()


def _empty(cards: list[dict]) -> set[str]:
    return {_tail(row["id"]) for row in cards if row["body_origin"] == "none"}


def test_no_player_visible_card_renders_empty(full_cards):
    new = sorted(_empty(full_cards))
    assert new == [], (
        "these action cards render with no body; write their text in the plug-in that builds them "
        "instead of leaving the title and cost alone: " + ", ".join(new))


def test_no_card_body_is_only_the_picker_sentence(full_cards):
    thin = sorted(_tail(row["id"]) for row in full_cards
                  if row["body_origin"] != "none" and _picker_only(row["body"]))
    assert thin == [], "these cards only say which option they pick, with no rule behind it: " + ", ".join(thin)


def test_every_effect_in_the_records_can_be_put_into_words():
    """A sheet prints each effect; an amount written as a word ("half_speed", "pb") must read as words too."""
    records = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
    numbers = {"numbers": {"pb": 4, "cl": 10, "key_mod": 3, "save_dc": 15}}

    def said(node):
        if isinstance(node, dict):
            if node.get("type"):
                yield _outcome(node, numbers)
            node = list(node.values())
        if isinstance(node, list):
            for each in node:
                yield from said(each)

    raw = [text for text in said(records) if re.search(r"half_|2\*|_speed|_up\b", str(text))]
    assert not raw
    assert _outcome({"type": "movement", "distance_ft": "half_speed"}, numbers) == "it moves up to half its Speed"
