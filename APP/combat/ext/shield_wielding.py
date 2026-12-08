"""Shared Shield held/presented queries: ``shield_in_hand``, ``wielding_a_shield``, ``shield_bonus``, ``shield_presented``
and ``wielded_weapons``, plus the ``orbiting`` placement query other Shield plug-ins read.
Shield identity itself is ``armour.shield_item_key``; this module adds the held/orbiting placement rule on top of it.

The old add-on (Guarded Stance, Orbiting Shield Disc and Active Defense payment and requirement) is kept read-only in
reference/addons/combat/ext/shield_wielding.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any


ORBITING_CONDITION = "condition:typed.orbiting_shield_disc"


# --------------------------------------------------------------------------- the shared answer
def shield_in_hand(engine: Any, actor: Any) -> bool:
    """Recorded possession wins; unmarked historical bundles retain their old permission."""
    from .. import armour, carry

    if actor is None or any(c.condition_id == armour.BROKEN_SHIELD for c in actor.conditions.values()):
        return False
    key = armour.shield_item_key(engine, actor)
    if key is not None:
        return not carry.lost_to_another_hand(actor, key)
    carrying = carry.carrying_of(engine, actor.entity_id)
    # Old saved inventories can lack a marker while retaining a compiled Shield
    # bonus. Unknown inventories and that positive legacy evidence keep permission.
    return carrying is None or armour.compiled_shield_bonus(engine, actor) > 0


def orbiting(engine: Any, actor: Any) -> bool:
    """Whether the released Shield still exists and orbits its owner.

    Read by combat/ext/shield_possession.py and combat/ext/shield_training.py.
    """
    if actor is None or not any(c.condition_id == ORBITING_CONDITION for c in actor.conditions.values()):
        return False
    from .. import armour
    from .item_lifecycle import is_destroyed

    key = armour.shield_item_key(engine, actor)
    return key is None or not is_destroyed(actor, key=key)


def wielding_a_shield(engine: Any, actor: Any) -> bool:
    """Whether ``actor`` counts as wielding a Shield for a talent that references one."""
    if actor is None or not actor.active:
        return False
    if shield_in_hand(engine, actor):
        return True
    if not orbiting(engine, actor):
        return False
    from .. import armour

    if any(c.condition_id == armour.BROKEN_SHIELD for c in actor.conditions.values()):
        return False
    key = armour.shield_item_key(engine, actor)
    if key is None:
        return True
    taken = any((c.data or {}).get("item_key") == key and (c.data or {}).get("held_by")
                and (c.data or {}).get("held_by") != actor.entity_id
                for c in actor.conditions.values())
    return not taken


def shield_bonus(engine: Any, actor: Any) -> int:
    """The Shield Bonus this fighter is earning right now, from ``combat/armour.py``."""
    from .. import armour

    if actor is None:
        return 0
    if shield_in_hand(engine, actor):
        return armour.shield_bonus_earning(engine, actor)
    if orbiting(engine, actor) and wielding_a_shield(engine, actor):
        return armour.compiled_shield_bonus(engine, actor)
    return 0


def shield_presented(engine: Any, actor: Any) -> bool:
    """Whether ``actor`` can present its Shield toward an incoming attack.

    The fight has no facing, so presenting a Shield means holding it ready: :func:`shield_in_hand` (possession,
    not dropped, taken or broken) and the shared hand occupancy (``combat/ext/hand_occupancy.py``) must give the
    Shield its own hand, rather than leaving it in overflow because every hand is already used for something else.
    """
    if actor is None or not actor.active:
        return False
    if not shield_in_hand(engine, actor):
        return wielding_a_shield(engine, actor)
    from .. import armour, carry
    from . import hand_occupancy

    if carry.carrying_of(engine, actor.entity_id) is None:
        return True  # a legacy bundle with no recorded inventory kept shield_in_hand's old permission
    key = armour.shield_item_key(engine, actor)
    if key is None:
        return True
    occupied = hand_occupancy.occupancy(engine, actor)
    parts = hand_occupancy.hand_parts(engine, actor)
    return any(part in parts for part, owners in occupied.items() if f"shield:{key}" in owners)


def wielded_weapons(engine: Any, actor: Any) -> list[tuple[str, str]]:
    """(item key, display name) for every weapon this fighter is still holding."""
    from .. import carry

    carrying = carry.carrying_of(engine, actor.entity_id) or {}
    out = []
    for item in carrying.get("items") or []:
        if not isinstance(item, dict) or not item.get("weapon_action"):
            continue
        key = str(item.get("key") or "")
        if key and carry.holds(engine, actor, key):
            out.append((key, str(item.get("name") or key)))
    return out
