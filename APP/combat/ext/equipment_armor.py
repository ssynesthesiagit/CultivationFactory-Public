"""Shared sight helper: can_see(engine, viewer, seen).

It checks line of sight, obscurement, Blinded/Invisible conditions and senses without changing state, and is used by
other plug-ins (reaction_eligibility for Air guards, air_currents, altitude_abilities). The old Way of Armaments armour
talent add-on is kept read-only in reference/addons/combat/ext/equipment_armor.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any


def can_see(engine: Any, viewer: Any, seen: Any) -> bool:
    """A clear sight line not hidden by an area (combat/stealth.py sees), the viewer not Blinded and the one it looks at not Invisible
    (unless the viewer's senses see through that: combat/senses.py sees_hidden)."""
    from .. import senses, stealth

    if not stealth.sees(engine, viewer, seen):
        return False
    held = {c.condition_id for c in viewer.conditions.values()}
    if "condition:typed.blinded" in held or "condition:core.blinded" in held:
        return senses.sees_hidden(engine, viewer, seen)
    if any(c.condition_id in ("condition:typed.invisible", "condition:core.invisible") for c in seen.conditions.values()):
        return senses.sees_hidden(engine, viewer, seen)
    return True
