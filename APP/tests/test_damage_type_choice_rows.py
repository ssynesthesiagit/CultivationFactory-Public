"""Damage type choices are presented to the player and applied to the roll."""
from __future__ import annotations

from types import SimpleNamespace

from combat import typed_executor as executor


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
    total, damage_type = executor.damage_roll(ctx, effect)
    return total, damage_type, asked


def test_printed_choice_is_typed_as_the_list_and_made_by_the_chooser(monkeypatch) -> None:
    """Both printed shapes: one list form, and the chooser is asked exactly those types and its answer carries."""
    for types in (["necrotic", "piercing"], ["fire", "necrotic", "psychic"]):
        expected = set(types)
        effect = {"type": "damage", "dice": {"count": 1, "sides": 8}, "damage_types": types}
        total, damage_type, asked = _roll(monkeypatch, effect)
        assert total == 7
        assert len(asked) == 1, asked
        offered = [kind.lower() for kind in asked[0]]
        assert len(offered) == len(expected) and set(offered) == expected, (offered, expected)
        assert damage_type == asked[0][-1], damage_type


def test_single_printed_type_is_unchanged(monkeypatch) -> None:
    """A row printing one type is still that type: no choice is invented for it."""
    effect = {"type": "damage", "dice": {"count": 1, "sides": 8}, "damage_types": ["piercing"]}
    total, damage_type, asked = _roll(monkeypatch, effect)
    assert total == 7
    assert asked == [["PIERCING"]], asked
    assert damage_type == "PIERCING", damage_type
