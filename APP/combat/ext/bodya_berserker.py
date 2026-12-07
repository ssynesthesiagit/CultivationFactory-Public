"""The generic ``if_condition`` typed effect: run nested effects only against this activation's targets that already carry
a named condition.

The old add-on is kept read-only in reference/addons/combat/ext/bodya_berserker.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect


@effect("if_condition")
def if_condition(ctx: Any, eff: dict[str, Any]) -> None:
    """Generic gate: run nested ``effects`` only against whichever of this activation's own targets already carry the
    named condition (a bare name, e.g. "battered", resolved as ``condition:typed.<name>``, or a full condition id).
    Mirrors typed_executor.block_if_marked's shape for a plain condition instead of a placed mark; added here because
    Heaven-Crushing Exertion's own "if the target was already Battered, add 6d10 Force damage" was compiling as an
    unconditional bonus (no gate existed for a plain named condition, only for the mark system)."""
    from ..typed_executor import Context, run_effects

    name = str(eff.get("condition") or "").strip()
    nested = eff.get("effects") or []
    if not name or not nested:
        return
    condition_id = name if name.startswith("condition:") else f"condition:typed.{name}"
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets)
    subjects = [subject for subject in pool if subject is not None and any(c.condition_id == condition_id for c in subject.conditions.values())]
    if not subjects:
        return
    inner = Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, subjects, subjects[0] if len(subjects) == 1 else None, ctx.damage_cache)
    run_effects(inner, nested)
