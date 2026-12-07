"""The generic ``dice_unless_types`` reaction_amount field: a reaction effect may carry
``"dice_unless_types": {"types": [...], "dice": {...}}``; when the damage now being taken is none of those types, the
reduction rolls those dice instead (+ the row's own formula). Rows without the key are untouched.

The old add-on is kept read-only in reference/addons/combat/ext/bone_monarch.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import hook


@hook("reaction_amount")
def dice_unless_types(engine: Any, actor: Any, row: dict[str, Any], eff: dict[str, Any]) -> int | None:
    rule = (eff or {}).get("dice_unless_types")
    if not rule:
        return None
    current = str(getattr(engine, "_typed_pending_damage_type", None) or "").upper()
    if current and current in {str(kind).upper() for kind in rule.get("types") or []}:
        return None  # the ordinary dice
    from ..gate2_runtime_models import DiceSpec

    numbers = row.get("numbers") or {}
    dice = rule.get("dice") or {}
    bonus = int(numbers.get("key_mod", 0)) if str(eff.get("formula") or "") == "key_ability_modifier" else 0
    roll = engine.roller.roll(DiceSpec(count=int(dice.get("count") or 1), sides=int(dice.get("sides") or 8), modifier=bonus),
                              actor_id=actor.entity_id, reason=f"REACTION:{row.get('feature_id')}", critical=False)
    engine._record_roll(roll)
    return int(roll.total)
