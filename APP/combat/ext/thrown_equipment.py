"""Thrown copies leave the hand and use the table's existing dropped-item state.

Only newly compiled Thrown equipment opts in. Ordinary melee attacks, ammunition
weapons and legacy bundles are inert. Stock becomes individual copies so Drop,
Pick up, taking another actor's weapon, and carry weight share one identity.

Shared release/return_inscription helpers serve the normal attack hooks and
barrage_second_pass automatic misses: release the physical held copy, then
apply only its recorded Returning Inscription and native free-hand restrictions.

The ability add-ons that used this module are kept read-only in
reference/addons/combat/ext/thrown_equipment.py (STRIPALL 2026-12-07).
"""
from __future__ import annotations

import re
from types import SimpleNamespace

from ..weapon_delivery import is_weapon_hit, weapon_identity
from .. import carry



def copies(items):
    from factory_authoring.starting_kits import _authorities

    catalog = _authorities()[1]
    out, seen, changed = [], {}, False
    for item in items:
        source = item.get("item_id")
        properties = str(catalog.get(source, {}).get("properties") or "")
        if not re.search(r"\bThrown\b", properties, re.I):
            out.append(item)
            continue
        changed = True
        if item.get("combat_item_key"):
            out.append(item)
            number = 1 if item["combat_item_key"] == source else int(item["combat_item_key"].rsplit(".", 1)[-1])
            seen[source] = max(seen.get(source, 0), number)
            continue
        for _ in range(max(0, int(item.get("quantity", 1)))):
            seen[source] = seen.get(source, 0) + 1
            number = seen[source]
            # These are compile-time keys; the sheet and canonical kit stay intact.
            out.append({**item, "quantity": 1,
                        "combat_item_key": source if number == 1 else f"{source}.{number}",
                        "combat_weapon_key": "" if number == 1 else f"copy{number}",
                        **({"combat_name": f"{catalog[source]['name']} (copy {number})"} if number > 1 else {})})
    return out if changed else None


def traits(info):
    weapon = info["weapon"]
    if not re.search(r"\bThrown\b", str(weapon.get("properties") or ""), re.I):
        return None
    returning = any(row.get("enchantment_id") == "tianxia.treasure.enchantment.returning_inscription"
                    for row in weapon.get("enchantments") or [])
    return {"thrown_equipment": {"returning_inscription": returning}, "inventory_key": weapon.get("inventory_key")}


def equipment(ctx):
    """Return physical owner, base id, traits and possession condition, or None.

    A returning action keeps its launched copy across targets; a borrowed copy's
    condition remains on its physical owner. No additional weapon is invented.
    """
    base = weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None))
    action = ctx.engine.action_catalog.get(base)
    if action is None:
        return None
    contract = (action.parameters.get("typed") or {}).get("thrown_equipment")
    if contract is None:
        return None
    required = action.parameters.get("requires_held_weapon")
    if required:
        for owner in ctx.engine.state.actors.values():
            for iid, condition in owner.conditions.items():
                if condition.data.get("disables_action") == required and condition.data.get("held_by") == ctx.actor.entity_id:
                    return owner, required, contract, iid
        return None
    return ctx.actor, base, contract, None


def held(ctx, target, effect):
    if not is_weapon_hit(ctx, effect):
        return None
    action = ctx.engine.action_catalog.get(weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)))
    if action is None or "thrown_equipment" not in (action.parameters.get("typed") or {}):
        return None
    item = equipment(ctx)
    if item is None:
        return False
    owner, base, _, held_instance = item
    if held_instance is None and any(c.data.get("disables_action") == base for c in owner.conditions.values()):
        return False
    return None


def offered(engine, actor, candidate, action):
    if action is None:
        return None
    typed = action.parameters.get("typed") or {}
    if not typed.get("weapon"):
        return None
    ctx = SimpleNamespace(engine=engine, actor=actor, action=action, typed=typed)
    for effect in typed.get("effects") or []:
        if effect.get("type") == "attack" and held(ctx, None, effect) is False:
            return False
    return None


def remove(ctx, owner, iid):
    condition = owner.conditions.pop(iid)
    ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id,
        target_ids=(owner.entity_id,), payload={"condition_id": condition.condition_id, "instance_id": iid})


def reweigh(ctx):
    for actor in ctx.engine.state.actors.values():
        carry.refresh(ctx.engine, actor, ctx.source)


def release_on_roll(engine, event_type, kwargs):
    if event_type != "ATTACK_ROLLED":
        return
    from ..attack_provenance import current

    frame = current(engine)
    if frame is None or frame.get("thrown_released"):
        return
    if (kwargs.get("actor_id") != frame["actor_id"]
            or tuple(kwargs.get("target_ids") or ()) != (frame["target_id"],)
            or str((kwargs.get("payload") or {}).get("reason") or "").rsplit(":", 1)[0] != "ATTACK:" + frame["source"]):
        return
    ctx, effect = frame["context"], frame["effect"]
    if not is_weapon_hit(ctx, effect) or int(ctx.typed.get("range_ft") or 0) <= 5 or equipment(ctx) is None:
        return
    frame["thrown_released"] = True  # a reroll inside this scope never throws another copy
    release(ctx, engine.state.actors[frame["target_id"]], effect)


def release(ctx, target, effect):
    if not is_weapon_hit(ctx, effect) or int(ctx.typed.get("range_ft") or 0) <= 5:
        return
    item = equipment(ctx)
    if item is None:
        return
    owner, base, contract, iid = item
    carried = carry.item_of(carry.carrying_of(ctx.engine, owner.entity_id), weapon_action=base)
    if carried is None:
        return  # no physical inventory entry: no invented equipment
    from .item_cultivation import suppressed
    if contract["returning_inscription"] and suppressed(
            ctx.engine, owner.entity_id, carried["key"], "tianxia.treasure.enchantment.returning_inscription"):
        contract = {**contract, "returning_inscription": False}
    from ..carry import weapon_grips
    drawn = base in weapon_grips(ctx.engine, owner)  # read before the throw leaves the hand
    if iid is not None:
        remove(ctx, owner, iid)
    ctx.engine._apply_condition(owner, carry.DROPPED, ctx.source, ctx.actor.entity_id,
        expires_on="UNTIL_REMOVED", data={"item_key": carried["key"], "item_name": carried["name"],
            "disables_action": base, "dropped_at": target.position.model_dump(mode="json")})
    # The throw leaves the hand: a stowed grip frees it for the next weapon (SHEETHANDS1).
    # Only a drawn weapon is stowed, so legacy bundles (no managed readiness) keep their policy.
    from ..carry import set_weapon_readiness
    if drawn:
        set_weapon_readiness(ctx.engine, owner, base, False, source=ctx.source,
                             source_actor_id=ctx.actor.entity_id)
    ctx.damage_cache["thrown_copy"] = (owner.entity_id, base, contract, weapon_identity(ctx.engine, ctx.action.source_definition_id, ctx.typed, getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)))
    reweigh(ctx)
    if not contract["returning_inscription"]:
        _automated_rider(ctx, f"{ctx.action.display_name}: the weapon lands at {target.display_name}'s space; pick it up before using it again.")


def return_inscription(ctx, target, hit, effect):
    thrown = ctx.damage_cache.pop("thrown_copy", None)
    if thrown is None or not thrown[2]["returning_inscription"]:
        return
    return_copy(ctx, thrown, "Returning Inscription", magical=True)


def _automated_rider(ctx, text):
    """Return-path outcomes are automated by the engine (no GM call); mark the rider so it is not read as a GM ruling."""
    ctx.engine._append_event("GM_RIDER", ctx.source, actor_id=ctx.actor.entity_id,
                             target_ids=tuple(t.entity_id for t in ctx.targets), payload={"automated": True, "rider": text})


def return_copy(ctx, thrown, label, *, magical=False, clear_path=False):
    owner = ctx.engine.state.actors[thrown[0]]
    from ..item_uses import is_destroyed
    if is_destroyed(owner, weapon=thrown[1]):
        return  # A returning inscription cannot recreate a destroyed physical item.
    iid = next((iid for iid, c in owner.conditions.items()
                if c.data.get("disables_action") == thrown[1] and c.data.get("dropped_at")), None)
    if iid is None:
        return  # already taken or recovered during the attack
    # The throw stows its grip in release(); a returning weapon restores it below.
    # Explicit area prohibitions deny the item's magical return.
    spot = owner.conditions[iid].data["dropped_at"]
    if clear_path:
        from ..gate2_runtime_models import Position

        if not ctx.engine.grid.line_of_sight_between_cell_sets((Position(**spot),), ctx.engine._actor_cells(ctx.actor)):
            _automated_rider(ctx, f"{label} is blocked by Total Cover: the weapon stays where it landed; pick it up before using it again.")
            return
    for zone in ctx.engine.state.zones.values():
        rule = zone.trigger_profile.get("rule") or {}
        inside = any(cell.x == spot["x"] and cell.y == spot["y"] for cell in zone.affected_cells)
        if magical and zone.active and (rule.get("no_teleport") or rule.get("no_extradimensional_movement")) and inside:
            _automated_rider(ctx, "Returning Inscription is blocked: the weapon stays where it landed; pick it up before using it again.")
            return
    remove(ctx, owner, iid)
    # A returning weapon comes back to its grip; a thrown one was stowed above.
    from ..carry import set_weapon_readiness
    if owner.equipment_readiness.get(thrown[1]) == 0:
        set_weapon_readiness(ctx.engine, owner, thrown[1], True, source=ctx.source,
                             source_actor_id=ctx.actor.entity_id)
    if owner.entity_id != ctx.actor.entity_id:
        ctx.engine._apply_condition(owner, carry.DROPPED, ctx.source, ctx.actor.entity_id,
            expires_on="UNTIL_REMOVED", data={"disables_action": thrown[1], "held_by": ctx.actor.entity_id})
    reweigh(ctx)
    _automated_rider(ctx, f"{label}: the weapon returns to {ctx.actor.display_name}'s hand without an action.")
