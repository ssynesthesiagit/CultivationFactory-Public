"""Healing cut down as it lands: the ``intercept_healing`` record and its ``healing_pending`` reducer.

Records (typed effect "intercept_healing"): a small condition on the target, ``condition:typed.healing_intercept``:
  {"type": "intercept_healing", "applies_to": "target", "reduce": "pb", "kinds": ["hp", "temp_hp"], "each_from_cl": 11,
   "duration": "until_start_of_your_next_turn", "name": "..."}
  data {"reduce": n, "kinds": [...], "each": 0|1, "name": str, "label": str}. A "first time" record is used up by the first
  healing it cuts (CONDITION_REMOVED, reason CONSUMED); an "each" one lasts its duration. Healing of 0 is not cut.

The old add-on (Yin Diminish Recovery, Stillness Has Teeth, Reversing Pulse) is kept read-only in
reference/addons/combat/ext/healing_interception.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect, hook, note

RECORD = "condition:typed.healing_intercept"
WORDS = {"hp": "healing", "temp_hp": "Temporary Hit Points"}


@effect("intercept_healing")
def intercept_healing(ctx: Any, row: dict[str, Any]) -> None:
    from .. import typed_executor as te

    for subject in te._default_subject(ctx, row, harmful=True):
        if subject.active:
            place(ctx, subject, row)


def place(ctx: Any, subject: Any, row: dict[str, Any]) -> None:
    """Put one interception record (the ``intercept_healing`` row's shape) on ``subject``, from ``ctx.actor``."""
    from .. import typed_executor as te

    reduce = int(ctx.numbers.get("pb") or 2) if row.get("reduce") == "pb" else int(row.get("reduce") or 0)
    if reduce <= 0:
        return
    each = int(ctx.numbers.get("cl") or 1) >= int(row.get("each_from_cl") or 99)
    kinds = [str(kind) for kind in row.get("kinds") or ["hp"]]
    name = str(row.get("name") or ctx.action.display_name)
    what = " or ".join(WORDS.get(kind, kind) for kind in kinds)
    label = (f"{name}: {'each' if each else 'the first'} {what} it receives is {reduce} less "
             f"(until the start of {ctx.actor.display_name}'s next turn).")
    ctx.engine._apply_condition(subject, RECORD, ctx.source, ctx.actor.entity_id,
                                expires_on=te.effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                                data={"reduce": reduce, "kinds": kinds, "each": 1 if each else 0, "name": name, "label": label})


@hook("healing_pending")
def records(engine: Any, target: Any, amount: int, healer: Any, source: str, kind: str) -> int | None:
    held = sorted((c for c in target.conditions.values() if c.condition_id == RECORD and kind in ((c.data or {}).get("kinds") or [])),
                  key=lambda c: (int(c.applied_sequence or 0), c.instance_id))
    if not held or amount <= 0:
        return None
    from .condition_ownership import remove_instance

    total = 0
    for record in held:
        data = record.data or {}
        cut = min(int(data.get("reduce") or 0), amount - total)
        if cut <= 0:
            break
        total += cut
        note(engine, record.source_definition_id, target, f"{data.get('name') or 'A wound'}: {target.display_name}'s "
             f"{WORDS.get(kind, kind)} is {cut} less.", targets=[target])
        if not data.get("each"):
            remove_instance(engine, target, record.instance_id, record.source_definition_id)
    return total or None


@hook("status_description")
def _status(engine: Any, holder: Any, row: Any, data: Any) -> dict[str, Any] | None:
    if (row or {}).get("condition_id") != RECORD:
        return None
    text = str((data or {}).get("label") or "")
    return {"text": text} if text else None
