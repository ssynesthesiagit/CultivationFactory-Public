"""Wondrous equipment shared by the compiler and table loadout."""

from .ability_scores import base_scores, effective_score


def given_item_key(index, item):
    """Retain an item's inventory key when earlier belongings are left behind."""
    return (item or {}).get("_equipment_key") or f"given.{index}"


def wondrous_equipment(kit, owner_items):
    """Stable inventory keys and carried treasure records, from either acquisition path."""
    purchases = kit.get("resolved_treasure_purchases") or {}
    for index, row in enumerate(purchases.get("wondrous") or []):
        if isinstance(row, dict) and not row.get("_left"):
            yield f"wondrous.{index}", row
    for index, item in enumerate(owner_items or []):
        if (item or {}).get("kind") == "wondrous":
            yield given_item_key(index, item), item["record"]


def project_ability_equipment(sheet, treasures, worn):
    """Project immediate combat statistics, leaving the underlying build unchanged."""
    bonuses = {}
    for key, row in treasures:
        bonus = row.get("ability_enhancement")
        if key in worn and bonus:
            bonuses.setdefault(bonus["ability"], []).append(bonus["bonus"])
    if not bonuses:
        return sheet
    base = base_scores(sheet)
    scores = {ability: effective_score(score, bonuses.get(ability, ())) for ability, score in base.items()}
    if scores == base:
        return sheet
    from .table_advance import recompute_from_abilities

    return recompute_from_abilities(sheet, base, scores, equipment=True)


# --- Folded from APP/combat/ext/forged_treasure.py (ENGINEIN2D).


from typing import Any



def _conditional_damage(ctx: Any, effect_row: dict[str, Any]) -> None:
    """Bonus on-hit damage gated on the target already bearing one of ``when_target_condition`` (condition ids end in
    the printed name, e.g. "condition:typed.charmed" -> "charmed"). Delegates the actual roll and commit to
    block_damage so it rolls, types and resists exactly like any other on-hit damage effect."""
    target = ctx.target
    wanted = set(effect_row.get("when_target_condition") or ())
    if target is None or not wanted:
        return
    if not any(condition.condition_id.rsplit(".", 1)[-1] in wanted for condition in target.conditions.values()):
        return
    from . import typed_executor

    typed_executor.block_damage(ctx, {**effect_row, "type": "damage"})


def owned_treasures(kit, owner_items, attuning):
    """The treasures whose own rules hold for this fighter, and how many uses each has: a wondrous treasure it carries (worn, if it
    has a body slot; attuned, if it asks for that), and every batch of consumables."""
    uses = {}
    for key, row in wondrous_equipment(kit, owner_items):
        if (not row.get("body_slot") or key in attuning["worn"]) and (not row.get("attunement_slots") or key in attuning["attuned"]):
            uses.setdefault(row.get("treasure_id"), None)
    batches = [*((kit.get("resolved_treasure_purchases") or {}).get("consumables") or []),
               *(item["record"] for item in owner_items or [] if item.get("kind") == "consumable")]
    for row in batches:
        uses[row.get("consumable_id")] = (uses.get(row.get("consumable_id")) or 0) + int(row.get("batch_quantity") or 1)
    return uses


def stocked(uses, mechanics):
    """(the ability table with every consumable's use costing one piece of it, the pools of pieces and of printed charges). A record's
    ``charges`` is the treasure's number of charges; its costs, its options' and its parts', name them "charge"."""
    from .gate2_runtime_models import ResourceDefinition

    table, pools = dict(mechanics), []
    for key, quantity in uses.items():
        record = mechanics.get(key) or {}
        most = quantity or record.get("charges")
        if not most:
            continue
        name = record["name"] if quantity else f"{record['name']} charge"

        def named(cost):
            return [[{**part, "resource": name} if part.get("resource") == "charge" else part for part in one] for one in cost or []]

        if quantity:
            table[key] = {**record, "cost": [[{"resource": name, "amount": 1}]]}
        else:
            for part_key in (key, *record.get("split_into", ())):
                row = mechanics[part_key]
                table[part_key] = {**row, "cost": named(row.get("cost")), **({"options": [
                    {**option, "cost": named(option["cost"])} if option.get("cost") else option for option in row["options"]]} if row.get("options") else {})}
        resource = "resource:item." + key.rsplit(".", 1)[-1]
        pools.append({"name": name, "resource_id": resource, "definition": ResourceDefinition(resource_id=resource, initial=most, maximum=most)})
    return table, pools
