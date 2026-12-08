"""A printed damage-type choice is made through the one chooser, from the one typed form.

Every damage row that prints a choice ("Piercing or Necrotic", "Fire, Necrotic, or Psychic") stores
its types in the ordinary ``damage_types`` list; combat/typed_executor._damage_roll reads that list
with ``choose_damage_type``.  The old second marker ``type_choice`` said the same thing again as a
boolean and no live code read it, so it is gone from the typed data and from the parser.

These tests drive the damage block with real authority rows of different shapes (an on-hit row and a
failed-save row), read the printed types from the row's own printed line, and check that the chooser
is asked with exactly those types and that the type it answers is the type the damage carries.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from combat import typed_executor as executor
from factory_authoring.typed_mechanics import DAMAGE_TYPES

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
RULES_TEXT = ROOT / "authority/typed_mechanics/rules_text.json"

# Two printed choices with different shapes: an on-hit attack row and a failed-save row.
ON_HIT = ("BLOOD_BASE_BLOOD_THREAD", "effects[0].on_hit[0]")
ON_FAIL = ("ASH_TAL_SMOTHERING_CLOUD", "effects[0].on_fail[0]")
SINGLE = ("TAL_METAL_MERIDIAN_NAIL", "effects[0].on_hit[0]")


def _authority() -> dict:
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _row(mechanic: dict, path: str) -> dict:
    node = mechanic
    for name, index in re.findall(r"([A-Za-z_]+)|\[(\d+)\]", path):
        node = node[name] if name else node[int(index)]
    return node


def _printed_types(mechanic_id: str, effect: dict) -> list[str]:
    """The damage types the printed line names, read from the row's own printed evidence."""
    line = str(effect.get("evidence") or "")
    if not line:
        text = json.loads(RULES_TEXT.read_text(encoding="utf-8"))[mechanic_id]
        line = next((ln for ln in text.splitlines() if re.search(r"\bdamage\b", ln, re.I)), "")
    found = [kind.upper() for kind in DAMAGE_TYPES if re.search(rf"\b{kind}\b", line, re.I)]
    assert found, f"no printed damage type in {line!r}"
    return found


def _roll(monkeypatch, effect: dict) -> tuple[int, str, list[list[str]]]:
    """Run the damage block on one authority row; return its total, type, and the chooser's questions."""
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


def test_no_typed_row_carries_the_dead_type_choice_key() -> None:
    """One form per rule: the damage_types list is the choice, so no row repeats it as a boolean."""
    offenders = []

    def walk(node, mechanic_id, path):
        if isinstance(node, dict):
            if "type_choice" in node:
                offenders.append(f"{mechanic_id}:{path}")
            for key, child in node.items():
                walk(child, mechanic_id, f"{path}.{key}" if path else key)
        elif isinstance(node, list):
            for index, child in enumerate(node):
                walk(child, mechanic_id, f"{path}[{index}]")

    for mechanic_id, mechanic in _authority().items():
        walk(mechanic, mechanic_id, "")
    assert offenders == []


def test_printed_choice_is_made_from_the_damage_types_list(monkeypatch) -> None:
    """Both shapes: the chooser sees exactly the printed types, and the damage carries its answer."""
    mechanics = _authority()
    for mechanic_id, path in (ON_HIT, ON_FAIL):
        effect = _row(mechanics[mechanic_id], path)
        printed = _printed_types(mechanic_id, effect)
        assert len(printed) > 1, (mechanic_id, printed)
        total, damage_type, asked = _roll(monkeypatch, effect)
        assert total == 7
        assert len(asked) == 1 and set(asked[0]) == set(printed) and len(asked[0]) == len(printed), (mechanic_id, asked, printed)
        assert damage_type == asked[0][-1], (mechanic_id, damage_type)


def test_single_printed_type_is_unchanged(monkeypatch) -> None:
    """A row printing one type is still that type: no choice is invented for it."""
    mechanics = _authority()
    mechanic_id, path = SINGLE
    effect = _row(mechanics[mechanic_id], path)
    printed = _printed_types(mechanic_id, effect)
    assert len(printed) == 1, (mechanic_id, printed)
    total, damage_type, asked = _roll(monkeypatch, effect)
    assert total == 7
    assert asked == [printed]
    assert damage_type == printed[0]
