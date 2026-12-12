"""Generic typed effect types once bundled with the Way of Blood riders: the flat/nested marker lookup (effect_marker),
evented HP loss (lose_hp, the ``hp_cost`` effect), ``regain_half_dealt``, ``heal_to_half``, ``ac_becomes`` and the
fresh-each-turn ``rolled_burn`` with its turn_end reroll. Each is inert unless a typed row names it.

The old add-on is kept read-only in reference/addons/combat/ext/blood_riders.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any



def _marker(typed: dict[str, Any], name: str) -> dict[str, Any] | None:
    stack = list(typed.get("effects") or [])
    while stack:
        row = stack.pop()
        if isinstance(row, dict):
            if row.get("type") == name:
                return row
            for key in ("on_hit", "on_fail", "on_success", "effects"):
                stack.extend(row.get(key) or [])
    return None


def effect_marker(typed: dict[str, Any], name: str) -> dict[str, Any] | None:
    """Shared lookup for flat/nested legacy Court markers, using the existing Blood rider traversal."""
    return _marker(typed, name)


# ------------------------------------------------------------------------------------------------ costs and targets
def lose_hp(engine: Any, actor: Any, amount: int, source: str, *, floor: int = 0) -> int:
    """HP loss that ignores Resistance, reductions and Temporary HP (the same evented shape as Vital Transfusion)."""
    amount = max(0, min(int(amount), actor.current_hp - floor))
    if amount <= 0:
        return 0
    actor.current_hp -= amount
    engine._append_event("DAMAGE_COMMITTED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,), payload={
        "rolled_or_pending_damage": amount, "reduced_to": amount, "temporary_hp_absorbed": 0, "hp_damage": amount,
        "damage_type": "SELF", "remaining_hp": actor.current_hp})
    if actor.concentration is not None and actor.active:
        engine._concentration_check(actor, amount)
    return amount


def hp_cost(ctx: Any, eff: dict[str, Any]) -> None:
    lose_hp(ctx.engine, ctx.actor, int(eff.get("amount") or 0), f"{ctx.source}.hp_cost")


# ------------------------------------------------------------------------------------------------ damage and healing
def regain_half_dealt(ctx: Any, eff: dict[str, Any]) -> None:
    """Crimson Aura's failed save: "Take 4d8 Necrotic damage and you regain HP equal to half the damage dealt" -- the damage the
    failed branch just dealt this creature (after its save roll); a success regains nothing (the row sits in on_fail only)."""
    from ..typed_executor import block_healing

    target = ctx.target
    if target is None or not ctx.actor.active:
        return
    events = ctx.engine.events
    start = next((i for i in range(len(events) - 1, -1, -1) if events[i].event_type == "SAVE_ROLLED" and events[i].actor_id == target.entity_id), None)
    if start is None:
        return
    dealt = sum(int(e.payload.get("hp_damage") or 0) + int(e.payload.get("temporary_hp_absorbed") or 0) for e in events[start:]
                if e.event_type == "DAMAGE_COMMITTED" and target.entity_id in (e.target_ids or ()) and e.actor_id == ctx.actor.entity_id)
    if dealt // 2 > 0:
        block_healing(ctx, {"type": "healing", "applies_to": "self", "flat": dealt // 2, "evidence": "you regain HP equal to half the damage dealt"})


def heal_to_half(ctx: Any, eff: dict[str, Any]) -> None:
    from ..typed_executor import block_healing

    actor = ctx.actor
    room = max(0, actor.maximum_hp // 2 - actor.current_hp)
    amount = min(int(ctx.formula(eff.get("formula") or "pb") or 0), room)
    if amount > 0:
        block_healing(ctx, {"type": "healing", "applies_to": "self", "flat": amount, "evidence": str(eff.get("evidence") or "")})


def ac_becomes(ctx: Any, eff: dict[str, Any]) -> None:
    """"AC becomes 15": the difference to 15 from the AC it has now, for the effect's duration."""
    from ..typed_executor import block_ac_bonus
    from ..condition_text import ac as affliction_ac
    from ..armour import guard_broken_armor_class as broken_ac
    from .item_cultivation import refinement_ac
    from ..penalty_instances import armor_class as next_ac
    from ..path_numbers import ac as path_ac
    from ..armour import shield_ac_take_back

    actor = ctx.actor
    current = int(actor.armor_class) + int(ctx.engine._ac_modifier(actor)) + sum(int(v) for v in (affliction_ac(ctx.engine, actor), broken_ac(ctx.engine, actor), refinement_ac(ctx.engine, actor), next_ac(ctx.engine, actor), path_ac(ctx.engine, actor), shield_ac_take_back(ctx.engine, actor)) if isinstance(v, int))
    delta = int(eff.get("amount") or 0) - current
    if delta:
        block_ac_bonus(ctx, {**{k: v for k, v in eff.items() if k != "amount"}, "type": "ac_bonus", "applies_to": "self", "flat": delta})


# ------------------------------------------------------------------------------------------------ damage at the start of each turn
def _roll(engine: Any, actor_id: str, dice: str, reason: str) -> int:
    from ..gate2_runtime_models import DiceSpec

    count, sides = (int(part) for part in dice.split("d"))
    roll = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=0), actor_id=actor_id, reason=reason)
    engine._record_roll(roll)
    return int(roll.total)


def rolled_burn(ctx: Any, eff: dict[str, Any]) -> None:
    """"Take 3d8 Necrotic damage at the start of each turn" (Heart-Seizing Grip): the engine's own start-of-turn Burn, its dice rolled
    fresh for each turn (the next turn's roll is made when the holder's turn ends). Turn-start plug-in hooks may not deal damage
    (combat/ext/event_rider_damage.py), the Burn may."""
    from ..typed_executor import effect_expiry
    from .. import stances

    target = ctx.target
    dice = f"{int(eff['dice']['count'])}d{int(eff['dice']['sides'])}"
    if target is None or not target.active:
        return
    name = f"condition:typed.{stances.slug(eff.get('name') or ctx.action.display_name)}"
    ctx.engine._apply_condition(target, name, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, eff, target, condition=True),
                                data={"burn": _roll(ctx.engine, ctx.actor.entity_id, dice, f"BURN:{ctx.source}"), "burn_dice": dice,
                                      "type": str(eff.get("damage_type") or "necrotic").upper(),
                                      "label": f"{eff.get('name') or ctx.action.display_name}: {dice} {str(eff.get('damage_type') or 'necrotic').title()} damage at the start of each of its turns"})


def reroll_burns(engine: Any, actor: Any) -> None:
    """The next turn's roll, re-announced as the same condition instance (a saved fight replays the new roll; the repeat-save group
    that owns the instance keeps it)."""
    for iid, condition in list(actor.conditions.items()):
        dice = (condition.data or {}).get("burn_dice")
        if not dice:
            continue
        roll = _roll(engine, condition.source_actor_id or actor.entity_id, str(dice), f"BURN:{condition.source_definition_id}")
        actor.conditions[iid] = condition.model_copy(update={"data": {**condition.data, "burn": roll}})
        from ..state_events import record_instance_update

        record_instance_update(engine, actor, "condition", iid, actor.conditions[iid])
