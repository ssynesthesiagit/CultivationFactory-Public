"""A printed damage-type choice is made through the one chooser, from the one typed form.

Every damage row that prints a choice ("Piercing or Necrotic", "Fire, Necrotic, or Psychic") stores its
types in the ordinary ``damage_types`` list; combat/typed_executor._damage_roll reads that list with
``choose_damage_type``.  The old second marker ``type_choice`` said the same thing again as a boolean and
no live code read it, so it is gone from the typed data and from the parser.

The printed shapes are this test own synthetic printed lines, driven through the real parser and the real
damage block: what the parser types out of a printed line is exactly what the chooser is asked, and the
type it answers is the type the damage carries.  A row printing one type stays that type.  The reviewed
authority own damage rows are then read for their typed shape (their ``damage_types`` list and the words
"and"/"or" in their own printed line, never book sentences) to show the live data keeps the one form and
hands the chooser exactly the printed types.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from combat import typed_executor as executor
from factory_authoring.typed_mechanics import type_mechanic

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"

HEADER = """Action Type: Action
Range: 60 feet
Target: One creature
Duration: Instant
"""
# One printed line per shape: an on-hit attack row, a failed-save row, and a row with no choice to make.
ON_HIT = HEADER + """
Make one ranged attack.
On a hit, the target takes 4d8 Piercing or Necrotic damage.
"""
ON_FAIL = HEADER + """
The foe makes a Constitution saving throw.
On a failed save, it takes 2d6 Fire, Necrotic, or Psychic damage.
"""
SINGLE = HEADER + """
Make one ranged attack.
On a hit, the target takes 1d8 Piercing damage.
"""


def _walked(node, kind: str) -> list[dict]:
    """Every typed row of KIND under NODE, in document order."""
    rows: list[dict] = []

    def walk(child) -> None:
        if isinstance(child, dict):
            if child.get("type") == kind:
                rows.append(child)
            for value in child.values():
                walk(value)
        elif isinstance(child, list):
            for value in child:
                walk(value)

    walk(node)
    return rows


def _damage_rows(printed: str) -> list[dict]:
    """The damage rows the real parser types out of one printed mechanic."""
    mechanic = type_mechanic("TEST", "Synthetic", printed, kind="talent", sphere_id=None, source={})
    return _walked(mechanic["effects"], "damage")


def _authority() -> dict:
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _both_at_once(effect: dict) -> bool:
    """A row printing two types joined by "and" ("Force and Psychic damage") deals both at once, so the one
    chooser keeps the first listed; a row printing "or" (or a bare list) offers a choice among them."""
    line = str(effect.get("evidence") or "")
    return (len(effect.get("damage_types") or []) > 1
            and re.search(r"\band\b", line, re.I) is not None
            and re.search(r"\bor\b", line, re.I) is None)


def _plain_choice(effect: dict) -> bool:
    """A row whose damage type is chosen from its own printed list alone: no weapon, no inherited or declared type,
    no owner pick, no grouped bonus roll. Those rows are what the chooser answers for an ordinary printed choice."""
    return (len(effect.get("damage_types") or []) > 1
            and not _both_at_once(effect)
            and not any(effect.get(key) for key in ("damage_bonus_group", "weapon_damage", "inherit_damage_type",
                                                    "owner_chooses_type", "resolved_damage_type")))


def _roll(monkeypatch, effect: dict) -> tuple[int, str, list[list[str]]]:
    """Run the damage block on one typed row; return its total, its type, and the chooser questions."""
    asked: list[list[str]] = []

    def chooser(ctx, kinds, targets):
        asked.append(list(kinds))
        return kinds[-1]

    monkeypatch.setattr(executor, "choose_damage_type", chooser)
    monkeypatch.setattr(executor, "_effect_dice", lambda ctx, effect: None)
    monkeypatch.setattr(executor, "_damage_dice", lambda ctx, dice, effect, kinds: dice)
    monkeypatch.setattr(executor, "_roll", lambda ctx, spec, reason, **kwargs: 7)
    ctx = SimpleNamespace(
        damage_cache={}, targets=[object()], target=None, typed={}, engine=SimpleNamespace(),
        critical_hit=False, numbers={}, dice=lambda *args, **kwargs: None,
    )
    total, damage_type = executor._damage_roll(ctx, effect)
    return total, damage_type, asked


def test_printed_choice_is_typed_as_the_list_and_made_by_the_chooser(monkeypatch) -> None:
    """Both printed shapes: one list form, and the chooser is asked exactly those types and its answer carries."""
    for printed, expected in ((ON_HIT, {"necrotic", "piercing"}),
                              (ON_FAIL, {"fire", "necrotic", "psychic"})):
        rows = _damage_rows(printed)
        assert len(rows) == 1, printed
        effect = rows[0]
        assert "type_choice" not in effect, effect
        assert set(effect["damage_types"]) == expected and len(effect["damage_types"]) == len(expected), effect
        total, damage_type, asked = _roll(monkeypatch, effect)
        assert total == 7
        assert len(asked) == 1, asked
        offered = [kind.lower() for kind in asked[0]]
        assert len(offered) == len(expected) and set(offered) == expected, (offered, expected)
        assert damage_type == asked[0][-1], damage_type


def test_single_printed_type_is_unchanged(monkeypatch) -> None:
    """A row printing one type is still that type: no choice is invented for it."""
    rows = _damage_rows(SINGLE)
    assert len(rows) == 1, rows
    effect = rows[0]
    assert "type_choice" not in effect, effect
    assert effect["damage_types"] == ["piercing"], effect
    total, damage_type, asked = _roll(monkeypatch, effect)
    assert total == 7
    assert asked == [["PIERCING"]], asked
    assert damage_type == "PIERCING", damage_type


def test_reviewed_rows_feed_the_chooser_their_own_printed_types() -> None:
    """Live rows: the choice lives in damage_types, and the chooser is handed exactly the printed types."""
    rows = [row for mechanic in _authority().values() for row in _walked(mechanic.get("effects"), "damage")]
    assert rows, "the reviewed authority holds no damage row"
    typed = [row for row in rows if row.get("damage_types")]
    assert len(typed) > 100, "a damage row prints its types"
    both = [row for row in typed if _both_at_once(row)]
    choices = [row for row in typed if len(row["damage_types"]) > 1 and not _both_at_once(row)]
    assert both, "no reviewed row prints two types as \"X and Y\""
    assert len(choices) > 100, "reviewed rows still print a choice among types"
    for effect in rows:
        assert "type_choice" not in effect, effect
        offered = executor.damage_choices(effect)
        assert offered and all(isinstance(kind, str) and kind == kind.upper() for kind in offered), (offered, effect)
        if not effect.get("damage_types"):
            assert offered == ["UNTYPED"], (offered, effect)
            continue
        printed = [str(kind).upper() for kind in effect["damage_types"]]
        assert offered == (printed[:1] if _both_at_once(effect) else printed), (offered, printed)


def test_reviewed_choice_rows_reach_the_damage_block(monkeypatch) -> None:
    """Live choice rows, rolled: the chooser is asked the row own printed types and the damage carries its answer."""
    rows = [row for mechanic in _authority().values() for row in _walked(mechanic.get("effects"), "damage")]
    sampled = sorted((row for row in rows if _plain_choice(row)), key=lambda row: str(row.get("evidence") or ""))
    assert len(sampled) > 12, "reviewed rows that choose a damage type"
    for effect in sampled[:6] + sampled[-6:]:
        printed = [str(kind).upper() for kind in effect["damage_types"]]
        total, damage_type, asked = _roll(monkeypatch, effect)
        assert total == 7
        assert asked == [printed], (asked, printed)
        assert damage_type == printed[-1], (damage_type, printed)


def test_no_typed_row_carries_the_dead_type_choice_key() -> None:
    """One form per rule: the damage_types list is the choice, so no reviewed row repeats it as a boolean."""
    offenders = []

    def walk(node, mechanic_id, path):
        if isinstance(node, dict):
            if "type_choice" in node:
                offenders.append(mechanic_id + ":" + path)
            for key, child in node.items():
                walk(child, mechanic_id, (path + "." + key) if path else key)
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, mechanic_id, path + "[" + str(index) + "]")

    for mechanic_id, mechanic in _authority().items():
        walk(mechanic, mechanic_id, "")
    assert offenders == []
