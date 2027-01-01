"""Wondrous Treasures and consumables (Bible treasury) bought from the treasure budget.

One budget per character (draft §4): CL treasure budget x Background wealth
tier.  The signature weapon is bought first, then the Path's armour; the rest is
one purse for Wondrous Treasures and consumables, and what stays in it is the
character's money.  Whoever goes without the weapon or the armour keeps its price.  Only
one treasure beside weapon and armour may sit at the Realm's signature grade, and none if one of these does.
All of them together fit the character's four Attunement slots.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from rule_files import rule_sha256
from typing import Any, Sequence

from app.core import FoundryError

APP_ROOT = Path(__file__).resolve().parents[1]
AUTHORITY_PATH = "authority/Tianxia_Treasure_Catalog_Authority_R1.json"
ATTUNEMENT_SLOTS = 4
MAX_WONDROUS = 4
MAX_CONSUMABLE_BATCHES = 4


def _invalid(message: str, **details: Any) -> FoundryError:
    return FoundryError("TREASURE_CATALOG_INVALID", message, details=details or None)


@lru_cache(maxsize=1)
def authority() -> dict[str, Any]:
    path = APP_ROOT / AUTHORITY_PATH
    if path.is_symlink() or not path.is_file():
        raise _invalid("The treasure catalog authority file is missing.")
    data = path.read_bytes()
    return json.loads(data.decode("utf-8"))


def _by_id(kind: str, key: str) -> dict[str, dict[str, Any]]:
    return {row[key]: row for row in authority()[kind]}


def treasure_plan(target_cl: int, background_id: str, path_id: str, *, weapon_taken: bool = True, armor_taken: bool = True) -> dict[str, Any]:
    """How the budget splits for this character. Those from a poor home won or were given their weapon and armour, so these count for them at the rate of their wealth."""
    from factory_authoring.treasure_armor import armor_grade, chassis_options
    from factory_authoring.treasure_weapons import weapon_grade

    weapon = weapon_grade(target_cl, background_id)
    armor = armor_grade(target_cl, background_id) if chassis_options(path_id) else None
    budget = weapon["budget_gt"]
    rate = min(1, weapon["wealth"]["multiplier"])
    weapon_gt, armor_gt = weapon["appraisal_gt"] * rate, armor["appraisal_gt"] * rate if armor else 0
    armor_taken = armor_taken and bool(armor)
    cap = weapon["realm_cap"]
    return {
        "baseline_gt": weapon["baseline_gt"],
        "wealth_tier": weapon["wealth"]["wealth_tier"],
        "budget_gt": budget,
        "realm_cap": cap,
        "weapon_grade": weapon["grade"],
        "armor_grade": armor["grade"] if armor else None,
        "weapon_gt": weapon_gt,
        "armor_gt": armor_gt,
        "signature_used": weapon_taken and weapon["grade"] == cap or armor_taken and armor["grade"] == cap,
        "attunement_used": weapon_taken + armor_taken,
        "purse_gt": round(budget - weapon_gt * weapon_taken - armor_gt * armor_taken, 2),
    }


def _cost(kind: str, key: str, price: str, ids: Sequence[str]) -> float:
    rows = _by_id(kind, key)
    return sum(rows[value][price] for value in ids)


def left_gt(plan: dict[str, Any], wondrous_ids: Sequence[str], consumable_ids: Sequence[str]) -> float:
    """What is still in the purse after these purchases."""
    return round(plan["purse_gt"] - _cost("wondrous", "treasure_id", "value_gt", wondrous_ids)
                 - _cost("consumables", "consumable_id", "batch_price_gt", consumable_ids), 2)


def wondrous_options(plan: dict[str, Any], chosen_ids: Sequence[str], consumable_ids: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Wondrous Treasures still affordable, below the signature grade if it is taken, and attunable."""
    if len(chosen_ids) >= MAX_WONDROUS:
        return []
    rows = _by_id("wondrous", "treasure_id")
    chosen = [rows[value] for value in chosen_ids]
    order = authority()["grade_order"]
    cap = plan["realm_cap"]
    signature = plan["signature_used"] or any(row["grade"] == cap for row in chosen)
    remaining = left_gt(plan, chosen_ids, consumable_ids)
    slots = ATTUNEMENT_SLOTS - plan["attunement_used"] - sum(row["attunement_slots"] for row in chosen)
    return [
        row for row in authority()["wondrous"]
        if row["treasure_id"] not in chosen_ids
        and row["value_gt"] <= remaining
        and row["attunement_slots"] <= slots
        and order.index(row["grade"]) <= order.index(cap)
        and not (signature and row["grade"] == cap)
    ]


def consumable_options(plan: dict[str, Any], chosen_ids: Sequence[str], wondrous_ids: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Consumable batches still affordable at or below the Realm's grade."""
    if len(chosen_ids) >= MAX_CONSUMABLE_BATCHES:
        return []
    order = authority()["grade_order"]
    remaining = left_gt(plan, wondrous_ids, chosen_ids)
    return [
        row for row in authority()["consumables"]
        if row["consumable_id"] not in chosen_ids
        and row["batch_price_gt"] <= remaining
        and order.index(row["grade"]) <= order.index(plan["realm_cap"])
    ]


def resolve_treasure_catalog(
    *,
    target_cl: int,
    background_id: str,
    path_id: str,
    wondrous_ids: Sequence[str],
    consumable_ids: Sequence[str],
    weapon_taken: bool = True,
    armor_taken: bool = True,
) -> dict[str, Any]:
    """Validate the purchases in order and compile the Wondrous Treasures and consumable batches."""
    plan = treasure_plan(target_cl, background_id, path_id, weapon_taken=weapon_taken, armor_taken=armor_taken)
    for kind, ids, options, key, others in (
        ("wondrous", wondrous_ids, wondrous_options, "treasure_id", consumable_ids),
        ("consumable", consumable_ids, consumable_options, "consumable_id", wondrous_ids),
    ):
        chosen: list[str] = []
        for value in ids:
            if value not in {row[key] for row in options(plan, chosen, others)}:
                raise _invalid(f"A {kind} purchase is not legal within the treasure budget.", id=value)
            chosen.append(value)
    wondrous = [_by_id("wondrous", "treasure_id")[value] for value in wondrous_ids]
    consumables = [_by_id("consumables", "consumable_id")[value] for value in consumable_ids]
    return {
        "schema_version": "TianxiaFoundry.ResolvedTreasureCatalogPurchases.v1",
        "plan": plan,
        "wondrous": [
            {key: row[key] for key in ("treasure_id", "name", "item_type", "grade", "attunement_slots",
                                       "value_gt", "text", "body_slot", "ability_enhancement") if key in row}
            for row in wondrous
        ],
        "consumables": [
            {key: row[key] for key in ("consumable_id", "name", "family", "grade", "activation", "batch_quantity", "batch_unit", "batch_price_gt", "text")}
            for row in consumables
        ],
        "wondrous_value_gt": sum(row["value_gt"] for row in wondrous),
        "consumable_value_gt": sum(row["batch_price_gt"] for row in consumables),
        "left_gt": left_gt(plan, wondrous_ids, consumable_ids),
        "authority_sha256": rule_sha256(APP_ROOT / AUTHORITY_PATH),
    }
