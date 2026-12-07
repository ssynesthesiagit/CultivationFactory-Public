"""Shared Shield held/presented queries: ``shield_in_hand``, ``wielding_a_shield``, ``shield_bonus``, ``shield_presented``
and ``wielded_weapons`` (with the placement helpers they call: ``orbiting``, ``guarded_weapon``, ``talent_shield_key``),
and the ``row_allowed`` gate that reads the general typed ``requires_shield`` flag (combat/factory_compiler.py).
Shield identity itself is ``armour.shield_item_key``; this module adds the held/orbiting placement rule on top of it.

The old add-on is kept read-only in reference/addons/combat/ext/shield_wielding.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import hook

BLOCK = "shield_wielding"
ACTIVE_DEFENSE = "SHIELD_BASE_ACTIVE_DEFENSE"
COVER_ALLY = "TAL_SHIELD_COVER_ALLY"
REACTIVE_DEFENSE = "TAL_SHIELD_REACTIVE_DEFENSE"
BLOCKADE = "TAL_SHIELD_BLOCKADE"
GUARDED_CONDITION = "condition:typed.guarded_stance"
ORBITING_CONDITION = "condition:typed.orbiting_shield_disc"

#: The printed Shield talents that need a Shield in hand before they work ("Requirement: Wielding a Shield").
NEEDS_A_SHIELD = frozenset({ACTIVE_DEFENSE, COVER_ALLY, REACTIVE_DEFENSE, BLOCKADE})


def _row(engine: Any, actor: Any, kind: str) -> dict[str, Any] | None:
    return next((row for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, ())
                 if row.get("block") == BLOCK and row.get("kind") == kind), None)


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

    Retirement ends the override, not merely its AC benefit: a stale orbit
    condition must not override a later Guarded Stance choice either.
    """
    if actor is None or not any(c.condition_id == ORBITING_CONDITION for c in actor.conditions.values()):
        return False
    from .. import armour
    from .item_lifecycle import is_destroyed

    key = armour.shield_item_key(engine, actor)
    return key is None or not is_destroyed(actor, key=key)


def guarded_weapon(engine: Any, actor: Any) -> str | None:
    """The item key of the weapon Guarded Stance is treating as a Shield, while it is still held, or None."""
    held = next((c for c in actor.conditions.values() if c.condition_id == GUARDED_CONDITION), None)
    if held is None:
        return None
    from .. import carry

    key = str(held.data.get("weapon") or "")
    return key if key and carry.holds(engine, actor, key) else None


def talent_shield_key(engine: Any, actor: Any) -> str | None:
    """Physical Shield used by talents, independent of the just-applied broken condition.

    An inventory Shield must be held or legally orbiting; a stowed/taken/retired
    Shield cannot replace Guarded Stance's selected weapon. Breakage readers use
    this placement query before retiring the item through item_lifecycle.
    """
    if actor is None:
        return None
    from .. import armour, carry
    from .item_lifecycle import is_destroyed

    key = armour.shield_item_key(engine, actor)
    if key and not is_destroyed(actor, key=key):
        taken = any(c.data.get("item_key") == key and c.data.get("held_by")
                    and c.data.get("held_by") != actor.entity_id for c in actor.conditions.values())
        if (not carry.lost_to_another_hand(actor, key)
                or (orbiting(engine, actor) and _row(engine, actor, "orbiting") is not None and not taken)):
            return key
    return guarded_weapon(engine, actor) if _row(engine, actor, "guarded") is not None else None


def wielding_a_shield(engine: Any, actor: Any) -> bool:
    """Whether ``actor`` counts as wielding a Shield for a talent that references one."""
    if actor is None or not actor.active:
        return False
    if shield_in_hand(engine, actor):
        return True
    if orbiting(engine, actor) and _row(engine, actor, "orbiting") is not None:
        from .. import armour

        key = armour.shield_item_key(engine, actor)
        broken = any(c.condition_id == armour.BROKEN_SHIELD for c in actor.conditions.values())
        # The placement query also rejects retirement: an orbit condition is
        # permission to release the item, not evidence that the item still exists.
        return not broken and (key is None or talent_shield_key(engine, actor) == key)
    return _row(engine, actor, "guarded") is not None and guarded_weapon(engine, actor) is not None


def shield_bonus(engine: Any, actor: Any) -> int:
    """The Shield Bonus this fighter is earning right now.

    A held (or orbiting) Shield's, straight from ``combat/armour.py``. Zero for a Guarded Stance weapon: "The
    chosen weapon has a Shield Bonus of 0 unless another feature grants it a Shield Bonus."
    """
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

    Active Defense prints "does not function while you cannot present the Shield toward the incoming attack".
    The fight has no facing, so presenting a Shield means holding it ready: :func:`shield_in_hand` (possession,
    not dropped, taken or broken) and the shared hand occupancy (``combat/ext/hand_occupancy.py``) must give the
    Shield its own hand, rather than leaving it in overflow because every hand is already used for something else.
    Orbiting Shield Disc and Guarded Stance remain the printed "unless a talent says otherwise" exceptions,
    because they keep counting as wielding through :func:`wielding_a_shield`.

    Default-inert: asked only by the Shield talents that print a Shield requirement.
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


# --------------------------------------------------------------------------- the printed Requirement
@hook("row_allowed")
def needs_a_shield(engine: Any, actor: Any, row: dict[str, Any]) -> bool | None:
    """Active Defense's printed "Requirement: Wielding a Shield", and the talents that inherit it.

    Without this a fighter with no Shield answered every attack with the +2 AC for free, while Guarded Stance's
    printed "you may use Active Defense when you are not equipped with a Shield" sat on the table as a GM line for
    something the engine already did. Inert for a fighter whose compiled rows carry no Shield talent, and for a
    fighter whose talent is already answered by an orbiting Shield or a Guarded Stance weapon. A reviewed row may
    also carry the general typed flag ``requires_shield``, which this keeps for every talent that prints it.
    """
    if str(row.get("feature_id") or "") not in NEEDS_A_SHIELD and row.get("requires_shield") is not True:
        return None
    return None if shield_presented(engine, actor) else False


# --------------------------------------------------------------------------- Guarded Stance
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
