"""The ``damage_recipient_effects`` typed effect: nested rows run on the actual protected self/ally.

The old Way of Flowers add-on is kept read-only in reference/addons/combat/ext/flowers_sphere.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect


@effect("damage_recipient_effects")
def damage_recipient_effects(ctx: Any, row: dict[str, Any]) -> None:
    """Opt-in defensive follow-ups for the actual protected self/ally.

    Generic bystander reactions snapshot ``protects``; the self-damage path
    protects the reactor. Nested rows use ordinary explicit target semantics,
    rather than searching for another ally. No unstamped saved row changes.
    """
    from dataclasses import replace
    from ..typed_executor import run_effects

    subject = ctx.engine.state.actors.get(ctx.typed.get("protects") or ctx.actor.entity_id)
    if subject is None:
        return
    inner = replace(ctx, target=subject, targets=[subject], typed={**ctx.typed, "protects": subject.entity_id})
    run_effects(inner, row.get("effects") or [])
