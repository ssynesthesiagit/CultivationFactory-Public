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

from types import SimpleNamespace

from combat import typed_executor as executor
from factory_authoring.typed_mechanics import type_mechanic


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
    mechanic = type_mechanic("TEST", "Synthetic", printed, kind="talent", aspect_id=None, source={})
    return _walked(mechanic["effects"], "damage")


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
        actor=SimpleNamespace(conditions={}),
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
