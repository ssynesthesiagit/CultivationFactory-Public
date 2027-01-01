"""Wondrous Treasures and consumables (Bible treasury) bought from the treasure budget.

One budget per character (draft §4): CL treasure budget x Background wealth
tier.  The signature weapon is bought first, then the Path's armour; the rest is
one purse for Wondrous Treasures and consumables, and what stays in it is the
character's money.  Whoever goes without the weapon or the armour, or takes a lower
grade of it, keeps the difference.  The purse and the Realm's grade are the only
limits: what is attuned of it all is chosen later (combat/factory_compiler.py attunement).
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
GOODS = {"wondrous": ("treasure_id", "value_gt"), "consumables": ("consumable_id", "batch_price_gt")}  # the id and the price of each list


def _invalid(message: str, **details: Any) -> FoundryError:
    return FoundryError("TREASURE_CATALOG_INVALID", message, details=details or None)


@lru_cache(maxsize=1)
def authority() -> dict[str, Any]:
    path = APP_ROOT / AUTHORITY_PATH
    if path.is_symlink() or not path.is_file():
        raise _invalid("The treasure catalog authority file is missing.")
    data = path.read_bytes()
    return json.loads(data.decode("utf-8"))


@lru_cache(maxsize=None)
def goods(kind: str) -> dict[str, dict[str, Any]]:
    return {row[GOODS[kind][0]]: row for row in authority()[kind]}


@lru_cache(maxsize=None)
def first_met(kind: str) -> list[dict[str, Any]]:
    """What can be found or sold: not the later steps of a treasure that wakes ("The Only Arrow (Saint)"), which only its bearer comes to."""
    names = {row["name"] for row in authority()[kind]}
    return [row for row in authority()[kind] if row["name"].partition(" (")[0] not in names - {row["name"]}]


def treasure_plan(target_cl: int, background_id: str, path_id: str, *, weapon_taken: bool = True, armor_taken: bool = True,
                  weapon_grade: str | None = None, armor_grade: str | None = None) -> dict[str, Any]:
    """How the budget splits for this character. Those from a poor home won or were given their weapon and armour, so these count for them at the rate of their wealth."""
    from factory_authoring import treasure_armor, treasure_weapons

    weapon = treasure_weapons.weapon_grade(target_cl, background_id, weapon_grade)
    armor = treasure_armor.armor_grade(target_cl, background_id, armor_grade) if treasure_armor.chassis_options(path_id) else None
    budget = weapon["budget_gt"]
    rate = min(1, weapon["wealth"]["multiplier"])
    weapon_gt, armor_gt = weapon["appraisal_gt"] * rate, armor["appraisal_gt"] * rate if armor else 0
    return {
        "baseline_gt": weapon["baseline_gt"],
        "wealth_tier": weapon["wealth"]["wealth_tier"],
        "budget_gt": budget,
        "rate": rate,
        "realm_cap": weapon["realm_cap"],
        "weapon_grade": weapon["grade"],
        "armor_grade": armor["grade"] if armor else None,
        "weapon_gt": weapon_gt,
        "armor_gt": armor_gt,
        "purse_gt": round(budget - weapon_gt * weapon_taken - armor_gt * (armor_taken and bool(armor)), 2),
    }


def left_gt(plan: dict[str, Any], wondrous_ids: Sequence[str], consumable_ids: Sequence[str]) -> float:
    """What is still in the purse after these purchases."""
    return round(plan["purse_gt"] - sum(goods(kind)[key][GOODS[kind][1]] for kind, ids in (("wondrous", wondrous_ids), ("consumables", consumable_ids)) for key in ids), 2)


def too_dear(price: float, left: float) -> str | None:
    return f"{price:,.10g} gold taels. You have {left:,.10g} left." if price > left else None


def why_not(plan: dict[str, Any], kind: str, key: str, left: float) -> str | None:
    """Why this one cannot be bought with what is left: its grade lies above the Realm, or it costs more."""
    from factory_authoring.treasure_weapons import authority as weapons

    row, order = goods(kind)[key], authority()["grade_order"]
    if order.index(row["grade"]) > order.index(plan["realm_cap"]):
        return f"{row[GOODS[kind][1]]:,.10g} gold taels. {row['grade']}: from level {next(cl for cl, cap in weapons()['realm_cap_by_cl'] if order.index(cap) >= order.index(row['grade']))} on."
    return too_dear(row[GOODS[kind][1]], left)


def wondrous_options(plan: dict[str, Any], chosen_ids: Sequence[str], consumable_ids: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Wondrous Treasures up to the Realm's grade that the purse still pays for."""
    left = left_gt(plan, chosen_ids, consumable_ids)
    return [row for key, row in goods("wondrous").items() if key not in chosen_ids and not why_not(plan, "wondrous", key, left)]


def consumable_options(plan: dict[str, Any], chosen_ids: Sequence[str], wondrous_ids: Sequence[str] = ()) -> list[dict[str, Any]]:
    """The same for consumables, by the batch."""
    left = left_gt(plan, wondrous_ids, chosen_ids)
    return [row for key, row in goods("consumables").items() if key not in chosen_ids and not why_not(plan, "consumables", key, left)]


def resolve_treasure_catalog(
    *,
    target_cl: int,
    background_id: str,
    path_id: str,
    wondrous_ids: Sequence[str],
    consumable_ids: Sequence[str],
    weapon_taken: bool = True,
    armor_taken: bool = True,
    weapon_grade: str | None = None,
    armor_grade: str | None = None,
) -> dict[str, Any]:
    """Validate the purchases in order and compile the Wondrous Treasures and consumable batches."""
    plan = treasure_plan(target_cl, background_id, path_id, weapon_taken=weapon_taken, armor_taken=armor_taken, weapon_grade=weapon_grade, armor_grade=armor_grade)
    for kind, ids, options, key, others in (
        ("wondrous", wondrous_ids, wondrous_options, "treasure_id", consumable_ids),
        ("consumable", consumable_ids, consumable_options, "consumable_id", wondrous_ids),
    ):
        chosen: list[str] = []
        for value in ids:
            if value not in {row[key] for row in options(plan, chosen, others)}:
                raise _invalid(f"A {kind} purchase is not legal within the treasure budget.", id=value)
            chosen.append(value)
    wondrous = [goods("wondrous")[value] for value in wondrous_ids]
    consumables = [goods("consumables")[value] for value in consumable_ids]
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
