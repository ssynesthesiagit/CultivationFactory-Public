"""Compile a finished Factory character into a typed combat bundle the Gate 2 engine can load.

Owner 2026-09-24: combat is modular and rebuilt from current data, so this
compiler holds no per-character code.  Stats come from the owner character
sheet; weapons and armour from the constructed starting kit; abilities from
the typed mechanics authority (``factory_authoring.typed_mechanics``), each
becoming a ``TYPED`` action run by ``combat/typed_executor.py``.  Compilation diagnostics
remain separate from the character’s playable abilities.

Rules applied, each from the rules text itself:
- AC: one calculation applies.  Worn armour replaces the sheet's unarmored AC
  (base calculations replace each other) and a carried Shield adds its +2; see
  combat/armour.py, the single reader of both equipment slots.
- Walking Speed: the sheet's speed, less 10 feet when the wearer falls short of
  the worn armour's Strength requirement (2024), and at most 5 feet over the
  carrying capacity.
- Saving throws: ability modifiers; the Paths grant no save proficiencies.
- Weapon attacks: PB + STR, or the better of STR/DEX for Finesse, plus the
  treasure's Refinement Bonus to attack and damage.
"""

from __future__ import annotations

from .area_recipients import trigger_who

import copy
import hashlib
import json
import pickle
import re
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import armour, light_sources, senses as _senses
from rule_files import rule_json, rule_sha256
from .ability_scores import ABILITIES, ability_modifiers, base_scores
from .sheet_fields import (
    armor_class_basis, decode as _json, initiative_ability, maximum_hp, overall_cl, published_total,
    canonical_skill_name, published_skill_totals, saving_throw_totals, skill_ability, skill_rows,
)
from .treasure_equipment import (bound, given_item_key, item_parts, kit_armour, owned_treasures, per_charged_item, project_ability_equipment, stocked,
                                 weapon_hits, item_profile, named_arms, wondrous_equipment)
import path_keys
from .creature_types import from_record as printed_creature_types
from .creatures import core_abilities
from .display_text import augment_toggle_label
from .resource_labels import resource_name
from .effect_rows import walk_effects as _walk
from .gate2_runtime_models import ActionDefinition, ActorTemplate, DiceSpec, EconomyKind, ResourceDefinition
from .on_hit_data import require_on_hit
from .body_variants import BESIDE, REACH, far, inward, path_synergies, reach_of_rules, reaction_reach
from .chosen_system import system_of
from .borrowed_abilities import held_record, with_expressions, with_imprints
from .prefight import is_rite
from .reaction_plan import AUTO, mark, shown as shown_plan
from .action_variants import choice, cost_delta, variant, variant_name
from factory_authoring.typed_mechanics import dice_for_cl
from non_aspect_authority import method_mechanics

APP = Path(__file__).resolve().parents[1]
TYPED_AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
SCHEMA = "TianxiaTypedCharacterBundle.v1"
PATH_POOLS = path_keys.POOLS
from .inner_land import HONEY
RESOURCE_IDS = {**path_keys.CORE_IDS, "honey": HONEY, "martial_focus": "resource:core.martial_focus"}
_HARMFUL = {"save", "attack", "damage", "extra_damage", "condition", "forced_movement", "reaction_denied"}


def _saving_throw_proficiencies(stats: dict[str, Any]) -> list[str]:
    """Explicit proficiency provenance, independent of final numeric save totals.

    Owner sheets may declare saving_throw_proficiencies as an ability-ID list
    (or its JSON encoding). Absent/None means no declared proficiency, matching
    the owner Path baseline; totals never establish provenance. Invalid supplied
    declarations fail compilation instead of silently changing eligibility.
    """
    declared = _json(stats.get("saving_throw_proficiencies"))
    if declared is None or declared == "None":
        return []
    if not isinstance(declared, list) or any(not isinstance(a, str) or a not in ABILITIES for a in declared):
        raise ValueError("saving_throw_proficiencies must be a list of STR, DEX, CON, INT, WIS, CHA")
    return [ability for ability in ABILITIES if ability in declared]

_DAMAGE_TYPES = ("ACID", "BLUDGEONING", "COLD", "FIRE", "FORCE", "LIGHTNING", "NECROTIC", "PIERCING", "POISON", "PSYCHIC",
                 "RADIANT", "SLASHING", "THUNDER")


def _dealt_damage_type(precondition: Any) -> str | None:
    """'When Wind Lash deals slashing damage' -> 'SLASHING'.

    A modifier precondition of this shape gates the modifier's rows on the strike actually
    dealing that damage type; apply_modifiers stamps it as ``requires_dealt_damage_type`` and
    combat/effect_eligibility.eligible reads it. Any other precondition wording stamps nothing.
    """
    match = re.search(r"\bdeals\s+([A-Za-z]+)\s+damage\b", str(precondition or ""), re.I)
    if match and match.group(1).upper() in _DAMAGE_TYPES:
        return match.group(1).upper()
    return None


def _weapon_damage_types(text: str) -> list[str]:
    """'1d8 Piercing or Slashing' -> ['PIERCING', 'SLASHING']: the wielder picks per attack."""
    return [word.upper() for word in re.findall(r"[A-Za-z]+", text or "") if word.upper() in _DAMAGE_TYPES] or ["BLUDGEONING"]


def _dice(text: str) -> tuple[DiceSpec, str]:
    """'1d4 Piercing or Slashing' -> (1d4, 'PIERCING')."""
    match = re.match(r"^\s*(\d+)d(\d+)\s+([A-Za-z]+)", text or "")
    if not match:
        return DiceSpec(count=1, sides=4, modifier=0), "BLUDGEONING"
    return DiceSpec(count=int(match.group(1)), sides=int(match.group(2)), modifier=0), match.group(3).upper()


def _treasure_row(treasure: dict[str, Any], key: str, inventory_key: str) -> dict[str, Any]:
    return {"item_id": treasure["chassis"]["item_id"], "name": treasure.get("name") or treasure["chassis"]["name"],
            "damage": treasure["chassis"]["damage"], "properties": treasure["chassis"].get("properties") or "", "weapon_family": treasure["chassis"].get("weapon_family"),
            "refinement": int(treasure.get("refinement_bonus") or 0), "treasure": True, "key": key,
            "enchantments": list(treasure.get("enchantments") or []), "material": treasure.get("material"),
            "treasure_id": treasure.get("treasure_id"), "inventory_key": inventory_key}


def _catalog_weapon(item_id: Any) -> dict[str, Any] | None:
    """A mundane weapon outside the treasure chassis list (a simple spear such as the duan qiang) as its SRD row.

    Without this a carried weapon gets no attack action at all, so its every option is silently unreachable.
    """
    from factory_authoring.starting_kits import item_definition
    definition = item_definition(str(item_id or "")) or {}
    if definition.get("category") != "weapon":
        return None
    return {"item_id": str(item_id), "name": definition.get("name") or str(item_id), "damage": definition.get("damage") or "",
            "properties": definition.get("properties") or "", "weapon_family": definition.get("weapon_family")}


def _weapon_rows(kit: dict[str, Any], given: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The treasure weapon first, then weapons the owner gave, then every mortal weapon in the kit."""
    from factory_authoring.treasure_weapons import chassis_options

    chassis = {row["item_id"]: row for row in chassis_options()}
    rows = []
    treasure = kit.get("resolved_treasure_weapon")
    if isinstance(treasure, dict) and treasure.get("chassis"):
        rows.append(_treasure_row(treasure, "treasure", "treasure_weapon"))
    for index, item in enumerate(given or []):
        if isinstance(item, dict) and item.get("chassis"):
            rows.append(_treasure_row(item, f"given{index + 1}", item["inventory_key"]))
    replaced = [row["item_id"] for row in rows]
    for item in kit.get("items") or []:
        if item.get("combat_item_key") and item.get("item_id") in replaced:
            replaced.remove(item["item_id"])
            continue  # the refined item is one physical copy, just as in carrying
        row = chassis.get(item.get("item_id")) or _catalog_weapon(item.get("item_id"))
        key = str(item.get("combat_weapon_key") or "")
        if row and all(existing["item_id"] != row["item_id"] or existing.get("treasure") or existing["key"] != key for existing in rows):
            rows.append({"item_id": row["item_id"], "name": item.get("combat_name") or row["name"], "damage": row["damage"],
                         "properties": row.get("properties") or "", "refinement": 0, "treasure": False, "key": key, "enchantments": [],
                         "weapon_family": row.get("weapon_family"), "inventory_key": item.get("combat_item_key") or row["item_id"]})
    return rows


_POUNDS_RE = re.compile(r"(\d+(?:\.\d+)?)(?:\s*/\s*(\d+))?\s*lb", re.I)
_SIZE_CARRY = {"tiny": 0.5, "small": 1, "medium": 1, "large": 2, "huge": 4, "gargantuan": 8}


def _pounds(text: Any) -> float | None:
    if str(text or "").strip() in ("—", "-", "–"):
        return 0.0  # the book's "—": negligible (a bell, ink, paper)
    match = _POUNDS_RE.search(str(text or ""))
    if not match:
        return None
    return float(match.group(1)) / (float(match.group(2)) if match.group(2) else 1.0)


def _item_words(row: dict[str, Any]) -> str:
    """What an item does, as printed: a treasure's own text, material and enchantments; a weapon's or armour's statistics."""
    added = [f"**{one['name']}.** {one['text']}" for one in [*(row.get("enchantments") or []), *(row.get("enhancements") or [])] if one.get("text")]
    stats = "; ".join(f"{label} {row[key]}" for key, label in (("damage", "Damage"), ("properties", "Properties:"), ("armor_class", "Armour Class"))
                      if row.get(key) not in (None, "", "—"))
    return "\n\n".join(filter(None, [row.get("text"), (row.get("material") or {}).get("property_text"), *added, stats]))


def _carrying(identity: dict[str, Any], kit: dict[str, Any], owner_items: list[dict[str, Any]], strength: int,
              base_ac: int | None = None, mods: dict[str, int] | None = None,
              armor_note: str | None = None, *, worn_treasures: tuple[str, ...] = (), metal_weight=1) -> dict[str, Any]:
    """2024 Carrying Capacity (Tianxia's books use the term without defining it): 15 x Strength pounds for a Small or
    Medium creature, doubled per size above. The kit's items (the mundane catalog's printed weights), the treasure weapon
    and armour (their base item's weight; a kit item of the same base counts once) and the items the owner gave.
    ``items`` lists each one with a stable key, for the table's Items panel and dropping things in a fight (owner
    2026-09-27: "we should have a tab for items and equipment. Dropping things should also be an option").

    "worn" means the item starts on the body, whether it is armour or a treasure in a worn slot.
    For body armour, ``base_ac``/``mods`` use the same wearing decision as combat/armour.py;
    ``armor_note`` explains when the armour is carried rather than worn.
    """
    from factory_authoring.starting_kits import _authorities
    from .carry import item_constraints, is_metal, _not_metal

    catalog = _authorities()[1]
    carried: list[dict[str, Any]] = []
    treasures = [("treasure_weapon", row) for row in (kit.get("resolved_treasure_weapon"),) if isinstance(row, dict) and row.get("chassis")]
    treasures += [(key, row) for key, row in kit_armour(kit, owner_items) if row.get("chassis")]
    treasures += [(given_item_key(index, row), row.get("record") or {}) for index, row in enumerate(owner_items)
                  if isinstance(row, dict) and row.get("kind") != "wondrous" and (row.get("record") or {}).get("chassis")]
    replaced = [str(row["chassis"].get("item_id") or "") for _, row in treasures]
    seen: dict[str, int] = {}
    for item in kit.get("items") or []:
        if not isinstance(item, dict):
            continue
        quantity = int(item.get("quantity") or 1)
        if item.get("item_id") in replaced:  # the treasure is this item, refined
            replaced.remove(item["item_id"])
            quantity -= 1
        if quantity > 0:
            item_id = str(item.get("item_id") or item.get("name") or "item")
            seen[item_id] = seen.get(item_id, 0) + 1
            key = item.get("combat_item_key") or (item_id if seen[item_id] == 1 else f"{item_id}.{seen[item_id]}")
            carried.append({"key": key, "item_id": item_id, "name": str(item.get("combat_name") or item.get("name") or item_id), "quantity": quantity,
                            "printed": _item_weight(catalog, item.get("item_id")), "category": (catalog.get(item.get("item_id")) or {}).get("armor_category"),
                            "stealth": (catalog.get(item.get("item_id")) or {}).get("stealth"), **item_constraints(item),
                            "text": _item_words(catalog.get(item.get("item_id")) or {}),
                            **({"combat_weapon_key": item["combat_weapon_key"]} if item.get("combat_weapon_key") else {})})
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    for key, row in treasures:
        chassis = row["chassis"]
        profile = item_profile(row, mechanics)
        printed = chassis.get("weight") or _item_weight(catalog, chassis.get("item_id"))
        if "weight_times" in profile and _pounds(printed) is not None:
            printed = f'{_pounds(printed) * profile["weight_times"]:g} lb'
        carried.append({"key": key, "item_id": str(chassis.get("item_id") or ""), "name": str(row.get("name") or chassis.get("name")), "quantity": 1,
                        "printed": printed, "category": chassis.get("armor_category"),
                        "stealth": profile.get("stealth", chassis.get("stealth")), "treasure": True, "on_body": row is kit.get("resolved_treasure_armor"),
                        "attunement_slots": _treasure_slots(key, row), **item_constraints(row), "text": _item_words(row),
                        **({"material_id": row["material"]["material_id"]} if row.get("material") else {}),
                        **({"protected": True} if profile.get("protected") else {})})
    for key, row in wondrous_equipment(kit, owner_items):
        carried.append({"key": key, "item_id": str(row.get("treasure_id") or row.get("custom_id") or ""),
                        "name": str(row.get("name") or "Wondrous Treasure"), "quantity": 1,
                        "printed": row.get("weight") or _item_weight(catalog, (row.get("chassis") or {}).get("item_id")),
                        "category": (row.get("chassis") or {}).get("armor_category"), "treasure": True, "on_body": row is kit.get("resolved_treasure_armor"),
                        "body_slot": row.get("body_slot"), "attunement_slots": int(row.get("attunement_slots") or 0),
                        **({"ability_enhancement": row["ability_enhancement"]} if row.get("ability_enhancement") else {}),
                        **item_constraints(row), "text": _item_words(row)})
    worn = _worn_armor_key(carried, kit, base_ac, mods)
    weight, unweighed, items = 0.0, [], []
    for row in carried:
        pounds = _pounds(row["printed"])
        if pounds is None:
            unweighed.append(row["name"])
        else:
            if metal_weight != 1 and is_metal(row["item_id"]) and row.get("material_id") not in _not_metal():
                pounds *= metal_weight
            weight += pounds * row["quantity"]
        items.append({"key": row["key"], "item_id": row["item_id"], "name": row["name"], "quantity": row["quantity"],
                      "weight_lb": f"{(pounds or 0) * row['quantity']:g}", "kind": "armor" if row["category"] else "item",
                      **({"category": row["category"]} if row["category"] else {}),  # light, medium, heavy or shield
                      "worn": row["key"] == worn or row["key"] in worn_treasures,
                      **({"body_slot": row["body_slot"]} if row.get("body_slot") else {}),
                      **({"ability_enhancement": row["ability_enhancement"]} if row.get("ability_enhancement") else {}),
                      **({"shield": 1} if row["category"] == "shield" else {}),
                      **item_constraints(row),
                      **({"text": row["text"]} if row["text"] else {}),
                      **({"treasure": True} if row.get("treasure") else {}),
                      **({"combat_weapon_key": row["combat_weapon_key"]} if row.get("combat_weapon_key") else {}),
                      **({"material_id": row["material_id"]} if row.get("material_id") else {}),
                      **({"attunement_slots": row["attunement_slots"]} if row.get("attunement_slots") else {})})
    capacity = int(15 * int(strength or 10) * _SIZE_CARRY.get(str(identity.get("size") or "medium").lower(), 1))
    # Pounds as text: the bundle's canonical JSON carries no binary floats.
    # Armour that gives Disadvantage on Dexterity (Stealth) checks, worn: the Hide action rolls with it (combat/stealth.py).
    noisy = any(row["key"] == worn and str(row.get("stealth") or "").lower() == "disadvantage" for row in carried)
    return {"weight_lb": f"{weight:g}", "capacity_lb": capacity, "over": weight > capacity, "unweighed": sorted(set(unweighed)), "items": items,
            **({"armor_note": armor_note} if armor_note else {}),
            **({"stealth_disadvantage": True} if noisy else {})}


def equipment_list(owner_sheet: dict[str, Any], owner_items: list[dict[str, Any]] | None = None, attuned: Any = None,
                   *, left_behind: Any = None, validate: bool = False) -> dict[str, Any]:
    """Everything the character owns, weighed, and which treasures it is attuned to (for the sheet's Items tab; nothing
    left behind)."""
    identity = owner_sheet.get("identity") or {}
    kit = next((row.get("starting_kit") for row in owner_sheet.get("equipment") or [] if isinstance(row, dict) and row.get("starting_kit")), {}) or {}
    kit = _combat_equipment(kit)
    from factory_authoring.owner_items import equipped_armour

    equipped_kit, equipped_items = _leave_behind(kit, list(owner_items or []), left_behind)
    attuning = attunement(equipped_kit, equipped_items, attuned, sheet=owner_sheet, validate=validate)
    owner_sheet = project_ability_equipment(owner_sheet, wondrous_equipment(equipped_kit, equipped_items), attuning["worn"])
    given_armour = equipped_armour(owner_items or [])
    if given_armour:
        kit = {**kit, "resolved_treasure_armor": given_armour}
    _, kit = named_arms(kit, owner_items, attuning["attuned"])
    mods = ability_modifiers(owner_sheet)
    _always_on, base_ac = armour.sheet_ac_bonuses(owner_sheet, kit, mods, [])
    listing = _carrying(identity, kit, list(owner_items or []), base_scores(owner_sheet).get("STR", 10),
                        base_ac, mods, armour.carried_note(base_ac, kit, mods), worn_treasures=tuple(attuning["worn"]))
    listing["attunement"] = {"used": attuning["used"], "max": attuning["max"], "attuned": attuning["attuned"]}
    for item in listing["items"]:
        if item.get("attunement_slots"):
            item["attuned"] = item["key"] in attuning["attuned"]
    return listing


def stays_home(owner_sheet: dict[str, Any]) -> list[str]:
    """What stays at home when a finished character goes to a fight: body armour it does not wear, and, while the load is
    still more than it can carry, its ordinary gear, the heaviest first."""
    carrying = equipment_list(owner_sheet)
    spare = [row for row in carrying["items"] if row["kind"] == "armor" and not row["worn"] and not row.get("shield")]
    gear = [row for row in carrying["items"] if row["kind"] == "item" and not row.get("treasure") and ".weapon." not in row["item_id"]]
    load, home = float(carrying["weight_lb"]) - sum(float(row["weight_lb"]) for row in spare), spare
    for row in sorted(gear, key=lambda row: -float(row["weight_lb"])):
        if load <= carrying["capacity_lb"]:
            break
        load -= float(row["weight_lb"])
        home.append(row)
    return sorted(row["key"] for row in home)


def _skill_bonus(owner_sheet: dict[str, Any], skill: str, fallback: int) -> int:
    """Case-insensitive lookup of a listed total; fall back for unlisted skills."""
    totals = published_skill_totals(owner_sheet.get("ability_scores_and_statistics") or {},
                                    ability_modifiers(owner_sheet))
    return totals.get(canonical_skill_name(skill), int(fallback))


def compiled_skill_sheet(owner_sheet: dict[str, Any], mechanic_ids: list[str], mechanics: dict[str, Any],
                         mods: dict[str, int], pb: int, notes: list[str]) -> tuple[dict[str, Any], list[str]]:
    """General opt-in skill projections before every compiler skill consumer.

    general_flight_skills.compile_expertise returns changed named skill rows,
    diagnostic notes and wholly handled feature IDs. Explicit totals/ranks travel
    in the ordinary skill row format. Copy only after a contribution; caller input
    and old saved bundles are never changed. No reply preserves historical bytes.
    """
    from .flight import compile_expertise

    stats = owner_sheet["ability_scores_and_statistics"]
    reply = compile_expertise({
        "skill_rows": copy.deepcopy(skill_rows(stats, mods)), "owned_ids": tuple(mechanic_ids), "mechanics": mechanics,
        "mods": dict(mods), "pb": pb, "owner_sheet": owner_sheet,
    })
    if reply is None:
        return owner_sheet, []
    rows = copy.deepcopy(_json(stats.get("skills")) or [])
    if not isinstance(reply, dict):
        raise ValueError("compile_skill_bonuses must return a skill projection dictionary")
    for proposed in reply.get("skills") or []:
        if not isinstance(proposed, dict) or not isinstance(proposed.get("skill"), str) or type(proposed.get("bonus")) is not int:
            raise ValueError("A compiled skill requires a name and an integer bonus")
        name = canonical_skill_name(proposed["skill"])
        existing = next((index for index, row in enumerate(rows)
                         if isinstance(row, dict) and canonical_skill_name(row.get("skill")) == name), None)
        if existing is None:
            rows.append(copy.deepcopy(proposed))
        else:
            rows[existing] = {**rows[existing], **copy.deepcopy(proposed)}
    features = reply.get("handled_features") or []
    if any(not isinstance(source, str) or source not in mechanic_ids for source in features):
        raise ValueError("A compiled skill can claim only an owned feature")
    handled: set[str] = set(features)
    for note in reply.get("notes") or []:
        if not isinstance(note, str):
            raise ValueError("Compiled skill diagnostic notes must be strings")
        notes.append(note)
    return {**owner_sheet, "ability_scores_and_statistics": {**stats, "skills": rows}}, sorted(handled)


def _worn_armor_key(carried: list[dict[str, Any]], kit: dict[str, Any] | None = None,
                    base_ac: int | None = None, mods: dict[str, int] | None = None) -> str | None:
    """The body armour being worn: the treasure armour, else the first body armour in the kit (a shield is carried).

    With the character's AC basis this also asks whether it is worn at all: armour carried because the unarmored
    defense beats it is listed but never marked worn, which is the same decision combat/armour.py makes.
    """
    body = [row for row in carried if row.get("category") and row["category"] != "shield"]
    treasure = next((row for row in body if row.get("on_body")), None)
    if kit is not None and base_ac is not None and mods is not None and armour.wearing(base_ac, kit, mods) is None:
        return None
    return (treasure or (body[0] if body else {})).get("key")


def _leave_behind(kit: dict[str, Any], owner_items: list[dict[str, Any]], keys: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The kit and given items without what the owner leaves behind for this fight (owner 2026-09-27, the sheet's
    Items tab): kit items by key (item id, or id.N for a second of the same), "treasure_weapon", "treasure_armor",
    "given.N". A treasure is the kit item it was made from, refined, so that item stays behind with it."""
    drop = {str(key) for key in keys or []}
    if not drop:
        return kit, owner_items
    kit, refined = dict(kit), []
    for slot, key in (("resolved_treasure_weapon", "treasure_weapon"), ("resolved_treasure_armor", "treasure_armor")):
        if key in drop:
            refined.append(((kit.pop(slot, None) or {}).get("chassis") or {}).get("item_id"))
    purchases = kit.get("resolved_treasure_purchases") or {}
    if purchases.get("wondrous"):
        kit["resolved_treasure_purchases"] = {**purchases, "wondrous": [{**row, "_left": True} if f"wondrous.{index}" in drop and isinstance(row, dict) else row
                                                                         for index, row in enumerate(purchases["wondrous"])]}
    kept, seen = [], {}
    for item in kit.get("items") or []:
        if item and item.get("item_id") in refined:
            refined.remove(item["item_id"])
            if int(item.get("quantity") or 1) == 1:
                continue
            item = {**item, "quantity": int(item["quantity"]) - 1}
        item_id = str((item or {}).get("item_id") or (item or {}).get("name") or "item")
        seen[item_id] = seen.get(item_id, 0) + 1
        if (item.get("combat_item_key") or (item_id if seen[item_id] == 1 else f"{item_id}.{seen[item_id]}")) not in drop:
            kept.append(item)
    kit["items"] = kept
    return kit, [{**row, "_equipment_key": key} for index, row in enumerate(owner_items)
                 if (key := given_item_key(index, row)) not in drop]


def _treasure_slots(key: str, row: dict[str, Any]) -> int:
    """Attunement slots a treasure takes: the treasure weapon and armour one each (the creation plan's count,
    factory_authoring/treasure_catalog.py); a given item its own record's."""
    if key in ("treasure_weapon", "treasure_armor"):
        return int(row.get("attunement_slots", 1))
    return int(row.get("attunement_slots") or 0)


def attunement(kit: dict[str, Any], owner_items: list[dict[str, Any]], chosen: Any, *, sheet=None,
               validate: bool = False) -> dict[str, Any]:
    """Fit the prepared loadout to attunement and worn body slots.

    The default wears treasures in inventory order and leaves extras inactive;
    an explicit new selection is refused if two items compete for one slot.
    """
    from factory_authoring.treasure_catalog import ATTUNEMENT_SLOTS
    from .tabletop import TabletopError

    from .subpath_acquisition import acquired_features
    paths = (sheet or {}).get("path_and_subpath", {})
    levels = acquired_features(sheet or {}, Path(__file__).resolve().parents[1])
    owned = set(paths.get("path_feature_record_ids", ())) | set(paths.get("source_granted_subpath_feature_record_ids", ()))
    owned.update(r['feature_id'] for r in paths.get('earned_feature_occurrences', ()) if isinstance(r, dict) and r.get('feature_id'))
    owned = (owned - levels.keys()) | {k for k, v in levels.items() if v['cl'] >= v['min_cl']}
    arts = {k.rsplit('.', 1)[1] for k in owned if k.startswith('tianxia.subpath.qi.artifact_cultivator.feature.')}
    slots_max = 5 if 'treasure_resonance' in arts else ATTUNEMENT_SLOTS
    rows = []
    for key, slot in (("treasure_weapon", "resolved_treasure_weapon"), ("treasure_armor", "resolved_treasure_armor")):
        item = kit.get(slot) or {}
        if item.get("chassis"):
            rows.append((key, _treasure_slots(key, item), ""))
    rows.extend((key, int(row.get("attunement_slots") or 0), row.get("body_slot") or "")
                for key, row in wondrous_equipment(kit, owner_items))
    for index, row in enumerate(owner_items or []):
        record = (row or {}).get("record") or {}
        if (row or {}).get("kind") != "wondrous" and int(record.get("attunement_slots") or 0) > 0:
            rows.append((given_item_key(index, row), int(record["attunement_slots"]), ""))
    wanted = {str(key) for key in chosen} if chosen is not None else None
    strict = validate and wanted is not None
    attunable = [key for key, slots, _ in rows if slots]
    if strict and wanted.difference(attunable):
        raise TabletopError("TABLETOP_ATTUNEMENT_UNKNOWN", "That is not a carried treasure this character can attune to.", 400)

    attuned, worn, occupied, used = [], [], {}, 0
    for key, slots, body_slot in rows:
        if slots and wanted is not None and key not in wanted:
            continue
        if used + slots > slots_max:
            if strict:
                raise TabletopError("TABLETOP_ATTUNEMENT_FULL",
                                    f"That needs more than the character's {slots_max} attunement slots.", 409)
            continue
        slot = body_slot.casefold()
        maximum = 2 if slot == "fingers" else 1
        if slot and occupied.get(slot, 0) >= maximum:
            if strict and slots:
                raise TabletopError("TABLETOP_BODY_SLOT_FULL",
                                    f"You can wear only {maximum} {'treasure' if maximum == 1 else 'treasures'} in the {body_slot} slot.", 409)
            continue
        if slot:
            occupied[slot] = occupied.get(slot, 0) + 1
            worn.append(key)
        if slots:
            attuned.append(key)
            used += slots
    return {"attuned": attuned, "used": used, "max": slots_max, "live": bool(arts & {"treasury_emperor", "the_empty_slot_answers"}), "attunable": attunable, "worn": worn}


def _unattuned(kit: dict[str, Any], owner_items: list[dict[str, Any]], attuned: set[str], attunable: set[str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A treasure that needs attunement and isn't attuned fights as its base item: no refinement bonus, enchantments or material."""
    def plain(row: dict[str, Any]) -> dict[str, Any]:
        name = re.sub(r"\s*\+\d+\b", "", str(row.get("name") or (row.get("chassis") or {}).get("name") or "Treasure")).strip()
        return {**row, "refinement_bonus": 0, "enchantments": [], "enhancements": [], "material": None, "unattuned": True, "name": f"{name} (unattuned)"}
    kit = dict(kit)
    for key, slot in (("treasure_weapon", "resolved_treasure_weapon"), ("treasure_armor", "resolved_treasure_armor")):
        if key in attunable and key not in attuned and isinstance(kit.get(slot), dict):
            kit[slot] = plain(kit[slot])
    owner_items = [({**row, "record": plain(row["record"])} if (key := given_item_key(index, row)) in attunable and key not in attuned
                    and isinstance((row or {}).get("record"), dict) else row) for index, row in enumerate(owner_items or [])]
    return kit, owner_items


def _item_weight(catalog: dict[str, Any], item_id: Any) -> Any:
    """The catalog's printed weight, or for a Treasury and Armory weapon without one, the 2024 weight of its SRD equivalent
    (combat/rules/weapon_specials.json, owner-editable)."""
    return (catalog.get(item_id) or {}).get("weight") or (weapon_specials().get(str(item_id)) or {}).get("weight")


def _carries_shield(kit: dict[str, Any], owner_items: list[dict[str, Any]] | None = None) -> bool:
    """Any Shield the kit holds, in either storage slot (combat/armour.py is the one reader)."""
    return armour.carries_shield(kit, owner_items)


def _worn_armor(kit: dict[str, Any], base_ac: int | None = None, mods: dict[str, int] | None = None) -> str | None:
    """The body armour's category ("light", "medium", "heavy"), None when unarmoured; a shield is not body armour.

    With the character's unarmored AC this is the *worn* answer: armour carried because it is worse than going
    without it grants no category, so "while not wearing armour" features (Dragon Scales, Stone Skin) apply.
    """
    return armour.worn_armor_category(kit, base_ac, mods)


WEAPON_SPECIALS_PATH = Path(__file__).resolve().parent / "rules" / "weapon_specials.json"


def _weapon_rules() -> dict[str, Any]:
    return rule_json(WEAPON_SPECIALS_PATH)


def weapon_specials() -> dict[str, Any]:
    return _weapon_rules().get("weapons") or {}


def _has_property(properties: str, name: str) -> bool:
    """A whole weapon property: "Heavy" is not "Heavy-Headed", "Light" is not "Lightning"."""
    return bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", properties or ""))


def weapon_classes(paths: list[str], trained: list[str]) -> set[str]:
    """The classes of weapon that somebody on these Paths, or ``trained`` by an Aspect, can use."""
    classes = _weapon_rules()["proficiency"]["classes"]
    return {name for owner in (*paths, *trained) for name in classes.get(owner, ())}


def _weapon_proficiency(owner_sheet: dict[str, Any], ids: list[str], weapons: list[dict[str, Any]], *, choices: bool = True) -> list[bool]:
    """Owner 2026-09-26 ("proficiency if applicable"): each Path's weapon training (a Path added later adds its
    own), plus the Aspect abilities, talents and Subpath features that grant a weapon group, all listed in
    combat/rules/weapon_specials.json. A grant that lets the player choose ("one saber-profile weapon", Sniper
    Training's one ranged weapon) is not recorded on the sheet, so it covers the weapons the character carries,
    the treasure weapon first."""
    from character_creation.feature_choices import trainings
    from factory_authoring.starting_kits import _authorities

    rules = _weapon_rules().get("proficiency") or {}
    catalog = _authorities()[1]
    paths = (owner_sheet.get("path_and_subpath") or {}).get("path_record_ids") or []
    block = owner_sheet.get("aspects_and_talents") or {}
    trained = trainings(block)
    classes = weapon_classes(paths, trained)
    owned = {*ids, *trained, *(block.get("aspect_record_ids") or [])}
    names = [weapon["item_id"].split(".")[-1] for weapon in weapons]
    proficient = [(catalog.get(weapon["item_id"]) or {}).get("proficiency") in classes for weapon in weapons]
    for key, grant in (rules.get("grants") or {}).items():
        if key not in owned:
            continue
        groups = [(rules.get("groups") or {}).get(name, []) for name in _grant_groups(grant)]
        members = "*" if "*" in groups else [name for group in groups if isinstance(group, list) for name in group]
        eligible = [index for index, name in enumerate(names) if members == "*" or name in members]
        if grant.get("choose") and not choices:
            continue
        if grant.get("choose"):
            picked: list[str] = []
            for index in eligible:
                if names[index] not in picked and len(picked) < int(grant["choose"]) and not proficient[index]:
                    picked.append(names[index])
            eligible = [index for index in eligible if names[index] in picked]
        for index in eligible:
            proficient[index] = True
    return proficient


def _meets(requirement: Any, proficient: bool) -> bool:
    """A mastery's or maneuver's prerequisite (combat/rules/weapon_specials.json): "proficiency" or none."""
    return proficient if requirement == "proficiency" else True


# The 2024 weapon mastery properties, as typed effects on the weapon's attacks (owner 2026-09-26).
_UNTIL_YOUR_NEXT_TURN = "START_OF_SOURCE_NEXT_TURN"


def _mastery_effects(mastery: str | None, ability_mod: int, damage_type: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(on-hit effects, on-miss effects). Nick changes the off-hand attack's economy instead (compile_character)."""
    if mastery == "Cleave":
        return [{"type": "cleave", "ability_mod": ability_mod}], []
    if mastery == "Graze":  # a miss still deals the ability modifier as the weapon's damage type
        return [], ([{"type": "damage", "flat": ability_mod, "damage_types": [damage_type], "applies_to": "target"}] if ability_mod > 0 else [])
    if mastery == "Push":  # "if it is Large or smaller"
        return [{"type": "forced_movement", "distance_ft": 10, "direction": "away", "applies_to": "target", "max_size_cells": 2}], []
    if mastery == "Sap":
        return [{"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "its next attack roll", "applies_to": "target", "expires_on": _UNTIL_YOUR_NEXT_TURN}], []
    if mastery == "Slow":
        return [{"type": "speed", "amount": -10, "applies_to": "target", "expires_on": _UNTIL_YOUR_NEXT_TURN}], []
    if mastery == "Topple":
        return [{"type": "save", "ability": "CON", "on_fail": [{"type": "condition", "condition": "prone", "applies_to": "target"}]}], []
    if mastery == "Vex":  # Advantage on the next attack roll against that creature, until the end of your next turn
        return [{"type": "vex"}], []
    return [], []


def _maneuver_effect(maneuver: dict[str, Any]) -> dict[str, Any]:
    """A maneuver added to one hit: the target saves or suffers it."""
    if maneuver.get("pull_ft"):
        on_fail = [{"type": "forced_movement", "distance_ft": int(maneuver["pull_ft"]), "direction": "toward", "applies_to": "target"}]
    else:
        names = maneuver["condition"] if isinstance(maneuver["condition"], list) else [maneuver["condition"]]  # Pin: grappled and pinned
        on_fail = [{"type": "condition", "condition": str(name).lower(), "applies_to": "target",
                    **({"until_escape": True} if maneuver.get("until_escape") else {}),
                    **({"expires_on": _MANEUVER_ENDS[maneuver["ends"]]} if maneuver.get("ends") in _MANEUVER_ENDS else {})} for name in names]
    return {"type": "save", "ability": str(maneuver["save"]).upper(), "on_fail": on_fail, "first_hit_only": True,
            **({"max_size_larger": int(maneuver["max_size_larger"])} if maneuver.get("max_size_larger") is not None else {}),
            **({"advantage_if_larger": int(maneuver["advantage_if_larger"])} if maneuver.get("advantage_if_larger") is not None else {})}


_MANEUVER_ENDS = {"start_of_your_next_turn": "START_OF_SOURCE_NEXT_TURN", "end_of_its_next_turn": "END_OF_HOLDER_NEXT_TURN"}


def _melee_reach(properties: str) -> int:
    """Reach adds 5 feet (10 ft); "Reach 15" prints its own distance."""
    match = re.search(r"\bReach\b(?: (\d+))?", properties)
    return (int(match.group(1)) if match and match.group(1) else 10) if match else 5


def _require_maximum_hp(stats: dict[str, Any]) -> int:
    """Require a valid sheet maximum before any fighter can be admitted."""
    maximum = maximum_hp(stats)
    if maximum is not None:
        return maximum
    from app.core import FoundryError

    raise FoundryError("COMBAT_HIT_POINTS_INVALID",
                        "This character's sheet has no valid maximum Hit Points, so they cannot be sent into a fight. "
                        "Re-create the character to restore their hit points.", status_code=409)


def _attack_ability(options, *, sheet, owned_ids, mods, source, kind):
    """General selection seam for typed attack options and owned ability grants."""
    info = {"owner_sheet": sheet, "owned_ids": owned_ids, "mods": mods, "source": source, "kind": kind}
    selected = select(tuple(options), info)
    return selected if selected is not None else max(options, key=lambda ability: mods.get(ability, 0))


def _combat_equipment(kit):
    """General equipment normalization seam, shared by compilation and item lists.

    Optional combat_item_key/combat_weapon_key retain individual item identities
    across inventory, attack variants, and leave-behind choices
    (thrown_equipment.copies). None leaves equipment unchanged.
    """
    from .loadout import copies

    items = copies(kit.get("items") or [])
    if items is not None:
        kit = {**kit, "items": items}
    return kit


def _typed_numbers(sheet: dict[str, Any], mods: dict[str, int], pb: int) -> dict[str, int]:
    stats = sheet["ability_scores_and_statistics"]
    identity = sheet.get("identity") or {}
    actual_cl = overall_cl(identity)
    # General admission seam for an explicitly recorded Realm suppression.
    # Missing effective level preserves ordinary compilation; suppression can
    # reduce source authority, never grant levels above the acquired level.
    effective_cl = identity.get("effective_cultivation_level", actual_cl)
    if type(effective_cl) is not int or not 1 <= effective_cl <= actual_cl:
        raise ValueError("Effective Cultivation Level must be between 1 and the acquired level")
    key_mod = mods.get(path_keys.sheet_key(sheet), 0)
    return {"pb": pb, "save_dc": published_total(stats.get("technique_save_dc"), default=8 + pb + key_mod),
            "attack_bonus": published_total(stats.get("technique_attack_bonus"), default=pb + key_mod),
            "key_mod": key_mod, "con_mod": mods.get("CON", 0),
            "cl": effective_cl, "array_load": 1 + (effective_cl >= 10) + (effective_cl >= 15)}  # Formation Load


def _is_self_teleport(effect: Any) -> bool:
    return isinstance(effect, dict) and (effect.get("type") == "teleport" or (effect.get("type") == "movement" and effect.get("mode") == "teleport")) \
        and effect.get("applies_to") in (None, "self")


def _aims_at_a_foe(effect: dict[str, Any], reach_ft: int | None, unwrap_gates: bool = False) -> bool:
    """Whether this row lands on another creature, the only thing that makes an ability a hostile one (offered next to a
    foe, cast at a foe). A row that says "self", "ally" or "allies" is not aimed at a foe whatever its type (a Condition the
    user takes on, a Saving Throw an ally makes), and "creatures in the area" / "the attacker" with no reach to aim them
    is an aura or a trigger around the user (hunt 3, bug 3: Demon Emperor Incarnation, Deep Root Stance and 50 more self
    and ally forms needed a foe in 5 feet to be used at all, then landed their buff or their save on that foe).  The one
    exception is a Reaction denied to "the attacker": "do not provoke Opportunity Attacks from one creature of your
    choice" (Furnace Step) names a creature the user picks, so it still needs one aimed at.
    An ``extra_targets`` row whose own selector says ``who: hostile`` lands its nested effects on
    foes only (combat/extra_targets.py), so it aims at a foe whatever its nested rows are typed;
    without that selector it may land on allies, and its nested rows read as they are.
    An activated ability's ``if_*`` gate on its own target (``if_size_at_most``: "Huge or smaller
    foe: Strength save") unwraps when ``unwrap_gates`` is set, so the gate cannot change who the
    ability aims at; triggered rows keep their standing shape because their subject comes from
    the trigger event, not an activation aim."""
    if effect.get("deferred") or effect.get("stance") == "helpful":
        return False  # a later "once per turn when you hit, add 1d6" rides the user's own hits (fight audit 2026-09-29); "helpful": a boon, whatever its type
    applies = effect.get("applies_to")
    if applies in ("self", "ally", "allies") or (applies in ("enemies_in_area", "creatures_in_area") and not reach_ft):
        return False
    if applies == "attacker" and not reach_ft and effect.get("type") != "reaction_denied":
        return False
    # A mark placed on another creature is aimed at it too (Astra's audit, 2026-09-26: Mark the Waning could only
    # target allies); a mark on yourself or an ally is not. "harmful": a plug-in's effect aimed at a foe (combat/ext).
    if effect.get("type") == "mark" and effect.get("once_per_creature"):
        return False  # book-keeping ("a creature can benefit only once"), not something done to a foe (Meridian Stitch: Restore CP)
    if effect.get("type") == "extra_targets" and effect.get("who") == "hostile":
        # The wrapper lands on nobody itself: who=hostile lands its nested effects on foes only,
        # whatever they are typed, so a harmful nested row is aimed at a foe even though the wrapper
        # type itself is not (Heavenly Needle Sutra: up to PB enemies, each a Dexterity save). Any
        # other pool keeps its standing compilation (the fall-through below).
        return True
    if effect.get("chooser") == "target":
        return True  # "the target chooses: duck, or be shot at"
    if unwrap_gates and str(effect.get("type") or "").startswith("if_"):
        # The gate reads the ability's own target and holds the rows that land on it, so shape
        # derivation reads through it exactly as it would the unwrapped rows.
        return any(_aims_at_a_foe(child, reach_ft, unwrap_gates=True)
                   for child in effect.get("effects") or [] if isinstance(child, dict))
    return bool(effect.get("type") in _HARMFUL or effect.get("harmful") or (effect.get("type") == "mark" and applies in ("target", None)))


def _reach_feet(reach: dict[str, Any] | None, cl: Any = 1) -> tuple[int | None, int | None]:
    """A row's printed reach in feet, and the level-dependent value when it has one. Shared by every reading of a
    row's Range so a target point and the area's own placement can never disagree: "Self"/"unlimited" is None, a
    reviewed level-dependent range (Soundwalk Step: 30 / 60 / 90 feet) wins, and "sight" is the table's 120 feet."""
    reach = reach or {}
    feet = reach.get("feet") if reach.get("kind") in {"feet", "touch", "reach"} else None
    scaled = next((int(value) for low, high, value in reach.get("feet_by_cl") or []
                   if int(low) <= int(cl or 1) <= int(high)), None)
    if scaled is not None:
        feet = scaled
    long = reach.get('long_feet')
    if type(feet) is int and type(long) is int and 0 < feet < long:
        feet = long  # Public targeting covers both bands; typed metadata keeps the normal band.
    if reach.get("kind") == "sight":
        feet = 120
    return feet, scaled


def _placed_at_aim(area: dict[str, Any] | None, feet: int | None) -> bool:
    """Whether a line or cone is laid down at the point its user aims at instead of running out from them.

    A printed Range longer than the shape's own length is a placement range, not a length: Earthbind Line is
    "Range: 60 feet ... Area: 20-foot line", so the user picks a point up to 60 feet away and the 20-foot line is
    laid down starting there (hunt 68). Two cases are NOT placed, and keep running from the caster: a shape the
    authority marks ``centered_on_self`` (an aura or an emanation), and a shape whose own length IS the range
    (Heaven-Splitting Gale: a 300-foot line with Range 300 feet -- aiming 300 feet away and running 300 feet
    further would double its printed reach)."""
    if not area or area.get("shape") not in ("line", "cone") or area.get("centered_on_self"):
        return False
    size = int(area.get("size_ft") or 0)
    return bool(feet) and size > 0 and int(feet) > size


def _aimed_area(mechanic: dict[str, Any], cl: Any = 1) -> dict[str, Any] | None:
    """The area as the shapes that are laid down at the aim point are marked for combat/typed_executor.py
    ``in_area``: a ``placed`` line or cone starts AT the point its user chose and runs on away from them, every
    other line and cone runs out from the user. The printed area is returned unchanged otherwise, so an unplaced
    ability's compiled data stays exactly what it was."""
    area = mechanic.get("area")
    feet, _ = _reach_feet(mechanic.get("range"), cl)
    return {**area, "placed": True} if _placed_at_aim(area, feet) else area


def _target_kind(mechanic: dict[str, Any], cl: Any = 1) -> tuple[str, int | None]:
    area, reach = mechanic.get("area"), mechanic.get("range") or {}
    feet, scaled = _reach_feet(reach, cl)
    # Explicit reviewed creature domains reuse native recipients.allowed;
    # sight, range, Charm and plug-in restrictions remain authoritative.
    target = mechanic.get("target")
    if isinstance(target, dict) and target.get("kind") == "any_creature":
        return "ANY_CREATURE", feet
    if isinstance(target, dict) and target.get("any_side"):
        # Reviewed records that name no side in print (the auto5_spirit seals, Read the Vessel).
        # Their widening was the spirit_seals compile_action provider STRIPALL removed; range-less
        # records keep the old 5-foot fallback, so widening changes the side only, never the reach.
        return "ANY_CREATURE", feet or 5
    # Only an activated ability aims at a target its if_* gates can hold; a triggered row's subject
    # comes from the trigger event, so its gates do not unwrap here.
    unwrap_gates = not (mechanic.get("activation") or {}).get("trigger")
    side = target.get("kind") if isinstance(target, dict) else None
    if side == "object":
        return "OBJECT", feet
    # "Every enemy that ...", unasked: it finds them by itself, wherever they stand and whether they are seen, and is aimed at nobody.
    # An attack or gift beside them still needs its target, unless the trigger event names it.
    rows = mechanic.get("effects") or []
    finds = any(effect.get("type") == "extra_targets" and effect.get("choose") is False for effect in rows) and not (unwrap_gates and any(
        effect.get("type") != "extra_targets" and (effect.get("applies_to") in ("target", "ally") or _aims_at_a_foe(effect, feet, True))
        for effect in rows))
    harmful = side == "enemy" or side not in ("ally", "ally_or_self") and not finds and any(
        _aims_at_a_foe(effect, feet, unwrap_gates) for effect in mechanic.get("effects") or [])
    if not harmful and not (area and area.get("size_ft")) and any(_is_self_teleport(effect) for effect in mechanic.get("effects") or []):
        # "Teleport to an unoccupied space you can see within range" (Empty Step): the user picks a square (combat/gate4_engine.py
        # _action_candidates), not a creature; the reach is the teleport's own distance, else the printed range.
        distances = [int(effect["distance_ft"]) for effect in mechanic.get("effects") or []
                     if _is_self_teleport(effect) and str(effect.get("distance_ft") or "").isdigit() and int(effect["distance_ft"]) > 0]
        return "SELF", scaled if scaled is not None else max(distances) if distances else feet
    if area and area.get("size_ft"):
        if area.get("shape") in ("line", "cone"):
            # A separate numeric Range places the whole shape at a point within that distance (e.g. Earthbind Line:
            # Range 60 feet, Area 20-foot line), and _aimed_area marks the area so the shape is laid down there.
            # Self-origin shapes, and a line whose own length IS its range, are aimed by their own length.
            if _placed_at_aim(area, feet):
                return "CELL", int(feet)
            return "CELL", int(area["size_ft"])
        if feet:
            return "CELL", feet
        return "SELF", None
    if reach.get("kind") == "self" or not harmful and (finds or not feet and not reach.get("command")):
        return "SELF", None
    if harmful:
        return "HOSTILE_ENTITY", feet or 5
    return "ALLY_OR_SELF", feet or 5


def _foundation_resource(owner_sheet: dict[str, Any]) -> dict[str, Any] | None:
    """The character's Foundation resource (e.g. Mirror Trace), owner 2026-09-25: a
    ``ResourceDefinition`` so a typed cost like "Spend 1 Mirror Trace" has a pool to
    spend from, kept with its printed name so ``_costs`` can recognize that cost text
    without teaching the shared parser every Foundation's own resource name."""
    resource = (owner_sheet.get("foundation") or {}).get("resource") or {}
    name, resource_id, maximum = resource.get("name"), resource.get("resource_id"), resource.get("maximum")
    if not name or not resource_id or maximum is None:
        return None
    initial = resource.get("current", resource.get("initial_current", 0))
    # The combat id carries the printed name, since the table shows resources by their id ("Mirror Trace",
    # not "Dream Mirror Soul Anchor V0 2B"); the sheet's own id stays on the sheet.
    combat_id = "resource:foundation." + re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    return {"name": str(name), "resource_id": combat_id, "sheet_resource_id": str(resource_id),
            "definition": ResourceDefinition(resource_id=combat_id, initial=int(initial), maximum=int(maximum))}


def _named_list(named: Any) -> list[dict[str, Any]]:
    """The character's named resources, longest name first: its Foundation's pool and every Aspect or Path pool
    it uses (owner 2026-09-26). Accepts one Foundation resource (the older call sites) or the list."""
    rows = [named] if isinstance(named, dict) else list(named or [])
    return sorted(rows, key=lambda row: -len(row["name"]))


_NUMBER_WORDS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _named_match(text: str, named: Any) -> tuple[dict[str, Any], int | None] | None:
    """The named resource ``text`` mentions, with the number printed just before it ("Spend 2 Devoured Essence",
    "one Reagent Stock"); a key is read as its words ("inner sea depth" is Inner-Sea Depth)."""
    text = str(text or "").replace("’", "'")
    for row in _named_list(named):
        name = re.escape(row['name'].replace("’", "'")).replace(r"\-", "[- ]")
        for match in re.finditer(rf"(?:\b(\d+|one|two|three|four|five|a|an)\s+)?\b({name})(?:e?s)?\b", text, re.I):
            before = text[:match.start(2)].split()
            if row["name"].lower() in _GENERIC_POOL_NAMES and before and before[-1][:1].isupper() and not before[-1].isdigit():
                continue  # "Mark" the pool is not the last word of "Waning Mark" (audit F6)
            number = match.group(1)
            return row, (int(number) if number and number.isdigit() else _NUMBER_WORDS.get((number or "").lower()))
    return None


def _named_amount(value: Any, numbers: dict[str, Any], default: int) -> int:
    if isinstance(value, bool) or value is None or value == "none":
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    pb = published_total(numbers.get("pb"), default=2)
    if isinstance(value, str) and re.fullmatch(r"pb\+\d+", value):  # "pb+3": Proficiency Bonus + 3 (Constellation Circuit)
        return pb + int(value.split("+", 1)[1])
    if isinstance(value, str) and re.fullmatch(r"\d+xcl", value):  # "10xcl": ten times Cultivation Level
        return int(value[:-3]) * int(numbers.get("cl") or 1)
    if value == "pb+key_ability_modifier":  # Proficiency Bonus + the Path key ability modifier, at least 1 (Reagent Stock preparation)
        return max(1, pb + int(numbers.get("key_mod") or 0))
    if value == "double_pb+key_ability_modifier":  # the same with one more Proficiency Bonus (Sealed Dose)
        return max(1, 2 * pb + int(numbers.get("key_mod") or 0))
    return {"pb": pb, "cl": int(numbers.get("cl") or 1), "half_pb": pb // 2, "half_pb_up": (pb + 1) // 2,
            "double_pb": 2 * pb,
            "key_ability_modifier": max(1, int(numbers.get("key_mod") or 1))}.get(str(value), default)


# A pool name this generic ("Mark", "Essence", "Momentum") is a word, not a resource of its own.
_GENERIC_POOL_NAMES = {"mark", "marks", "bearing", "essence", "momentum", "pattern", "calamity", "measure", "remnant", "charge", "debt",
                       "point", "die", "token", "trace", "seed", "spark", "strain", "stack", "pulse", "echo", "edge"}


def _owner_labels(ids: list[str], mechanics: dict[str, Any], aspect_names: dict[str, str]) -> set[str]:
    """The Aspects, Foundations, Paths, Subpaths and Insights a character's abilities come from, labelled as
    resources.json labels a resource's owners."""
    labels = set()
    for key in ids:
        mechanic = mechanics.get(key) or {}
        if mechanic.get("aspect_id"):
            labels.add("Aspect: " + str(aspect_names.get(mechanic["aspect_id"]) or mechanic["aspect_id"]))
        for field, label in (("foundation_id", "Foundation"), ("subpath_id", "Subpath"), ("path_id", "Path")):
            if mechanic.get(field):
                labels.add(f"{label}: {mechanic[field]}")
        if mechanic.get("kind") == "cultivation_insight":
            labels.add(f"Insight: {key}")
    return labels


RESOURCE_REFERENCE_KEYS = frozenset({"resource", "resource_id", "min_resource", "max_resource", "costs",
                                     "into_resource", "from_resource"})


def _slug(name: str) -> str:
    """The id stem a named pool is compiled under: "Demon Spine" -> "demon_spine"."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _referenced_resource_slugs(ids: list[str], mechanics: dict[str, Any]) -> set[str]:
    """Stems of the resources the character's abilities name in their structured fields: a cost's resource, an effect's
    resource_id, a min_resource [id, amount] pair, a costs list of such pairs. A pool is linked by its name in the prose (evidence,
    trigger, cost text) or by this reference. The public export rewrites prose fields, so a pool linked only through
    the prose is compiled in the checkout and silently lost in the public tree; the structured references survive it."""
    found: set[str] = set()
    stack: list[Any] = [mechanics.get(key) or {} for key in ids]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack += node
        elif isinstance(node, dict):
            for key, value in node.items():
                if key in RESOURCE_REFERENCE_KEYS:
                    for item in (value if isinstance(value, list) else [value]):
                        if isinstance(item, list) and item:  # costs holds [id, amount] pairs
                            item = item[0]
                        if isinstance(item, str):
                            found.add(_slug(re.sub(r"^resource:[a-z]+\.", "", item)))
                stack.append(value)
    return found


def _named_pools(ids: list[str], mechanics: dict[str, Any], resources: dict[str, Any], numbers: dict[str, Any],
                 foundation: dict[str, Any] | None, aspect_names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Every named pool the character's own abilities gain, spend or cost: Devoured Essence, Charges, Merit Dice...
    Their printed maximum and starting amount come from the authority's ``resources`` (resources.json);
    a combat resource each, so gains land, costs are paid and nothing runs free."""
    texts: list[str] = []
    for key in dict.fromkeys(ids):
        mechanic = mechanics.get(key) or {}
        texts += [str((mechanic.get("activation") or {}).get("trigger") or "")]
        texts += [str(part.get("text") or part.get("resource") or "") for option in mechanic.get("cost") or [] for part in option]
        stack = [*(mechanic.get("effects") or []), *(effect for option in mechanic.get("options") or [] for effect in option.get("effects") or []),
                 *((mechanic.get("modifier") or {}).get("effects") or [])]
        while stack:
            effect = stack.pop()
            if isinstance(effect, dict):
                texts.append(str(effect.get("evidence") or ""))
                stack += [row for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects") for row in effect.get(branch) or []]
    text = " ".join(texts).replace("_", " ").replace("’", "'")
    owners = _owner_labels(ids, mechanics, aspect_names or {})
    referenced = _referenced_resource_slugs(ids, mechanics)
    rows = []
    for definition in resources.values():
        name = str(definition.get("name") or "")
        if definition.get("kind") != "pool" or not name or (foundation and name.lower() == foundation["name"].lower()):
            continue
        if not owners & set(definition.get("owners") or []):
            continue  # a pool of a Foundation/Path this character does not have
        if not re.search(rf"\b{re.escape(name)}(?:e?s)?\b", text, re.I) and _slug(name) not in referenced:
            continue
        maximum = _named_amount(definition.get("max"), numbers, 99)
        # A feature that raises the printed maximum while it runs (rider lane C7: Thousand-Hand Incarnation's "Battle Hands become
        # 2 x Proficiency Bonus"): the pool is compiled at the highest maximum for an owner of it; the feature's plug-in keeps the
        # ordinary maximum the rest of the time. {"max_if_owned": {feature id: amount}}; absent: unchanged.
        for feature_id, raised in (definition.get("max_if_owned") or {}).items():
            if feature_id in ids:
                maximum = max(maximum, _named_amount(raised, numbers, maximum))
        more = sum(_named_amount(amount, numbers, 0) for feature_id, amount in (definition.get("more_if_owned") or {}).items() if feature_id in ids)  # "+2 Prepared Limit"
        more += sum(_named_amount(((mechanics.get(key) or {}).get("pools") or {}).get(name.lower()), numbers, 0) for key in ids)  # what an owned ability adds to this pool
        maximum += more
        initial = maximum if definition.get("start") == "max" else min(maximum, _named_amount(definition.get("start"), numbers, 0) + (more if definition.get("start") else 0))
        resource_id = "resource:named." + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        rows.append({"name": name, "resource_id": resource_id,
                     "definition": ResourceDefinition(resource_id=resource_id, initial=initial, maximum=maximum)})
    return rows


@lru_cache(maxsize=1)
def _background_talents() -> dict[str, str]:
    """The Talent each Background Talent choice is, from the same routes the creation page offers."""
    rows = json.loads((APP / "catalog_authority/cat1/data/background_origin_talent_routes.v1.json").read_bytes())["records"]
    return {row["background_route_record_id"]: row["canonical_talent_id"] for row in rows}


def background_alias(key: str, mechanics: dict[str, Any]) -> str:
    """A Background Talent's own id as the Talent it is: one part of it when the Background names a part."""
    talent = _background_talents().get(key)
    if key in mechanics or talent is None:
        return key
    part = f"{talent}#{key.rsplit('.', 1)[1]}"
    return part if part in mechanics else talent


def _origin_insight_ids(owner_sheet: dict[str, Any]) -> list[str]:
    """The chosen Origin Insight. A Background's own id for it ends in the Insight's."""
    chosen = ((owner_sheet.get("background_and_origin") or {}).get("origin_insight") or {}).get("origin_insight_id")
    return ["tianxia.origin_insight." + chosen.rsplit("origin_insight.", 1)[1]] if chosen else []


def _selected_insight_ids(block: dict[str, Any]) -> list[str]:
    """Read acquired canonical IDs, never the builder's preference list.

    Occurrences preserve acquisition provenance; repeated occurrences of one
    Insight do not multiply the same combat grant. Printed repeatable stacking
    needs its own reviewed occurrence-aware implementation.
    """
    values = block.get("cultivation_insight_record_ids") or []
    values = list(values) if isinstance(values, list) else []
    occurrences = block.get("cultivation_insight_occurrences") or []
    if isinstance(occurrences, list):
        values.extend(row.get("record_id") for row in occurrences if isinstance(row, dict))
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and value.startswith("insight.")))


def _admit_insight_ids(ids: list[str], mechanics: dict[str, Any], diagnostics: list[str],
                       boundaries: dict[str, dict[str, Any]]) -> list[str]:
    """Admit selectable Insights and explain any rejected sheet entries."""
    insight_ids = {key for key in ids if isinstance(key, str) and key.startswith("insight.")}
    if not insight_ids:
        return ids
    from factory_authoring.insight_sources import INSIGHT_KIND, current_insight_sources

    failure = None
    try:
        current = current_insight_sources(APP)
    except (OSError, ValueError, TypeError):
        current = {}
        failure = "the fight cannot read this Insight's printed rules right now"
    allowed: set[str] = set()
    for key in sorted(insight_ids):
        mechanic = mechanics.get(key) or {}
        selected = current.get(key) or {}
        reason = failure
        if reason is None and not selected:
            reason = "this Insight is not in the current rules text"
        elif reason is None and (selected.get("insight_selectable") is not True or mechanic.get("insight_selectable") is not True):
            reason = "a character cannot choose this Insight"
        name = str(selected.get("name") or mechanic.get("name") or "")
        label = name or "This Insight"  # an unknown id has no printed name; the sheet supplies its own
        if reason:
            note = f"{label}: {reason}."
            if note not in diagnostics:
                diagnostics.append(note)
            boundaries[key] = {
                "id": key, "name": name, "status": "unavailable", "reason": reason,
                "table_applies": [], "explanation": "",
            }
            continue
        allowed.add(key)
        boundaries[key] = {
            "id": key, "name": name, "status": "build", "reason": "",
            "table_applies": [], "explanation": "",
        }
    return [key for key in ids if key not in insight_ids or key in allowed]


# What a compiled passive-traits row does, said the way a player reads it. The four
# kinds are the whole ``passive_trait`` block (combat/source_compilation.py), so this
# table cannot fall out of step with the adapter that writes the rows.
_INSIGHT_TRAIT_PHRASES = {
    "forced_movement_reduction": "anything that pushes or pulls you moves you {distance_ft} feet less",
    "standing_cost": "standing up from Prone costs {cost_ft} feet of your movement",
    "effective_size": "you count as {steps} size step larger for {purposes}",
    "grapple_escape_mode": "a creature escaping your Grapple rolls with {mode}",
}
# "0 feet of your movement" reads as a bug on a sheet; "costs you no movement" reads as the rule.
_INSIGHT_ZERO_STANDING = "standing up from Prone costs you no movement"
# The engine's roll modes are upper case enum values; a sheet sentence needs the rules word.
_INSIGHT_ROLL_MODES = {"ADVANTAGE": "Advantage", "DISADVANTAGE": "Disadvantage"}
# The purposes combat/source_compilation.py may name for a size comparison.
_INSIGHT_SIZE_PURPOSES = {"grapple": "grappling", "shove": "shoving", "forced": "being pushed or pulled",
                          "prone": "being knocked Prone", "comparison": "comparing sizes",
                          "brutal_shove": "a brutal shove", "overrun": "overrunning"}
# Printed condition and damage names, for "Advantage on saving throws against ...".
_INSIGHT_SAVE_SUBJECTS = {
    "poisoned": "the Poisoned condition", "damage:poison": "Poison damage",
    "frightened": "being Frightened", "charmed": "being Charmed", "prone": "being knocked Prone",
    "grappled": "being Grappled", "forced_movement": "being pushed or pulled",
    "blinded": "being Blinded", "deafened": "being Deafened", "restrained": "being Restrained",
    "bleeding": "Bleeding", "burning": "Burning", "exhaustion": "Exhaustion",
}
# When the fight offers a compiled reaction. Any other trigger keeps the generic words.
_INSIGHT_REACTION_TRIGGERS = {
    "attacked": "when a creature attacks you",
    "forced_moved": "when something forces you to move",
    "damaged": "when you take damage",
    "damaged_by_target": "when you are damaged",
    "target_damaged": "when your target is damaged",
    "ally_damaged": "when an ally is damaged",
    "creature_damaged": "when a creature is damaged",
    "damage_landed": "after a creature has taken damage",
    "save_failed": "when a creature fails a saving throw",
    "attack_declared": "when a creature declares an attack",
    "death": "when a creature dies",
    "turn_start": "at the start of a turn",
    "turn_end": "at the end of a turn",
}


def _insight_save_subject(value: str) -> str:
    return _INSIGHT_SAVE_SUBJECTS.get(value, str(value).split(":", 1)[-1].replace("_", " ").strip() or "that effect")


# Row types the phrase tables above already describe precisely. Their own printed
# sentence would only repeat the phrase, so it is not appended.
_INSIGHT_LABELLED_EFFECTS = {"path_passive", "resistance", "advantage"}
# Keys a typed effect tree can hide another effect under, so a choice inside a menu
# still names what the fight applies. The same walk the tests read.
_INSIGHT_EFFECT_KEYS = ("effects", "on_fail", "on_success", "on_hit", "on_miss", "options")


def _insight_effect_outcomes(effects: Any) -> list[str]:
    """The owner's own printed outcome for every effect this does not phrase itself.

    Checklist 13: a boundary sentence that names only a button, a trigger or a
    changed ability leaves the player guessing what the fight actually does. The
    sentence a reviewer typed into ``evidence`` is the owner's printed words, so it
    is used verbatim rather than a second guess at the same effect, and it is never
    shortened: a rule must not lose its end. An effect with no evidence contributes
    nothing, which keeps the boundary honest instead of padding it.
    """
    found: list[str] = []
    for row in effects if isinstance(effects, list) else []:
        if not isinstance(row, dict):
            continue
        if str(row.get("type") or "") not in _INSIGHT_LABELLED_EFFECTS:
            text = " ".join(str(row.get("evidence") or "").split()).strip(" .")
            if text and text not in found:
                found.append(text)
        for key in _INSIGHT_EFFECT_KEYS:
            found.extend(row for row in _insight_effect_outcomes(row.get(key)) if row not in found)
    return found


def _insight_outcome_clause(outcomes: list[str]) -> str:
    """``"...: <what it does>"`` for the boundary sentence, or empty when nothing applies."""
    return (": " + "; ".join(outcomes)) if outcomes else ""


def _insight_grant_label(row: dict[str, Any], insight_name: str) -> str:
    """One plain phrase naming what the fight now does by itself for an Insight.

    Used only for the sheet's automation boundary sentence. A compiled row's own
    ``name`` is often the Insight's own name, which tells a player nothing, so the
    typed fields are read instead. Anything this does not recognise falls back to
    the row's name, and a row with neither says so rather than guessing. A Reaction
    or an always-on benefit that this cannot phrase also carries the printed outcome
    the reviewer's effect supplies, so the sentence says what it does and not only
    when it fires.
    """

    block = str(row.get("block") or "")
    kind = str(row.get("kind") or row.get("type") or "")
    if block == "passive_trait" and kind in _INSIGHT_TRAIT_PHRASES:
        if kind == "standing_cost" and not int(row.get("cost_ft") or 0):
            return _INSIGHT_ZERO_STANDING
        values = dict(row)
        values["purposes"] = " or ".join(_INSIGHT_SIZE_PURPOSES.get(str(value), str(value)) for value in row.get("purposes") or [])
        values["mode"] = _INSIGHT_ROLL_MODES.get(str(row.get("mode") or ""), str(row.get("mode") or ""))
        return _INSIGHT_TRAIT_PHRASES[kind].format(**values)
    if kind == "resistance" and row.get("damage_types"):
        types = ", ".join(str(value).capitalize() for value in row["damage_types"])
        return f"damage of type {types} is halved"
    if kind == "save_advantage":
        subjects = [_insight_save_subject(str(value)) for value in row.get("against") or []]
        return ("Advantage on saving throws against " + ", ".join(subjects)) if subjects else "Advantage on the saving throws it lists"
    if block == "generic":
        trigger = _INSIGHT_REACTION_TRIGGERS.get(kind, "when its printed condition is met")
        paid = [f"{part['amount']} {resource_name(str(part['resource_id']), part['amount'])}" for part in row.get("costs") or []
                if isinstance(part, dict) and part.get("resource_id") and part.get("amount")]
        outcomes = _insight_effect_outcomes(row.get("effects"))
        return (f"a Reaction {trigger}" + (f" costing {', '.join(paid)}" if paid else "")
                + _insight_outcome_clause(outcomes))
    name = str(row.get("name") or "").strip()
    if name and name != insight_name:
        return name + _insight_outcome_clause(_insight_effect_outcomes(row.get("effects")))
    return f"an always-on {kind.replace('_', ' ')} benefit" if kind else name


def _insight_modifier_label(row: dict[str, Any], insight_name: str, modifier: dict[str, Any] | None = None) -> str:
    """One plain phrase naming the change an Insight makes to another ability.

    ``modifier`` is the record's own typed modifier from the built authority, so the
    sentence can say what the change does instead of naming only the ability it lands
    on (checklist 13). A modifier whose effects carry no printed outcome is reported
    by what it changes, which is what the fight then does with it.
    """
    what = ", ".join(dict.fromkeys(str(value) for value in row.get("targets") or [] if value))
    label = str(row.get("name") or "")
    prefix = f"{insight_name}: "
    detail = label[len(prefix):].strip() if label.startswith(prefix) else ""
    outcomes = _insight_effect_outcomes((modifier or {}).get("effects"))
    return f"a change to {what or 'another ability'}" + (f" ({detail})" if detail else "") \
        + _insight_outcome_clause(outcomes)


def _insight_action_label(action: ActionDefinition) -> str:
    """One plain phrase naming a compiled Insight button, its economy, price and effect."""

    economy = {"ACTION": "an Action", "BONUS_ACTION": "a Bonus Action", "REACTION": "a Reaction",
               "FREE": "a Free action", "NONE": "an always-available action"}.get(str(action.economy), "an action")
    paid = [f"{amount} {resource_name(resource, amount)}" for resource, amount in action.costs if amount]
    typed = (action.parameters or {}).get("typed") or {}
    outcomes = _insight_effect_outcomes(typed.get("effects")) + _insight_effect_outcomes(typed.get("modifiers"))
    return (f"{economy} button for {action.display_name}" + (f", costing {', '.join(paid)}" if paid else "")
            + _insight_outcome_clause(outcomes))


_BOUNDARY_FIELDS = ("id", "name", "status", "table_applies", "explanation")


def _insight_boundaries(boundaries: dict[str, dict[str, Any]], applied: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Settle each owned Insight's boundary once every grant has been compiled.

    ``applied`` maps an Insight id to the plain names of the things the fight now
    does by itself for it (an always-on benefit, a reaction, a button, a change to
    another ability). With no combat grant, the Insight belongs to the build.

    """
    rows: list[dict[str, Any]] = []
    for key in sorted(boundaries):
        row = boundaries[key]
        names = list(dict.fromkeys(str(value) for value in applied.get(key) or [] if value))
        label = row["name"] or "This Insight"
        row["table_applies"] = names
        reason = str(row.get("reason") or "")
        if names:
            row["status"] = "automated"
            row["explanation"] = f"{label} works by itself in a fight: " + "; ".join(names) + "."
        elif reason:
            row["status"] = "unavailable"
            row["explanation"] = f"{label} is unavailable: {reason}."
        else:
            row["status"] = "build"
        rows.append({field: row[field] for field in _BOUNDARY_FIELDS})
    return rows


def _foundation_feature_ids(owner_sheet: dict[str, Any]) -> list[str]:
    """The character's Foundation contributes its stage's printed features (cumulative),
    owner 2026-09-25 -- on top of the numeric passives already folded into the sheet's
    own statistics at creation (non_aspect_authority/foundation_mechanics.py)."""
    from non_aspect_authority.foundation_features import working_features

    return [row["id"] for row in working_features(owner_sheet)]


_AMOUNTS = ("damage", "extra_damage", "damage_modifier", "temp_hp", "healing", "add_support", "repair")


def _joined(base: list[dict[str, Any]], extra: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The ability's own effects and an added option's: what the option does is part of what a failed save costs."""
    base, extra = copy.deepcopy(base), copy.deepcopy(extra)
    if base and base[0]["type"] == "save":
        where = [row for row in extra if row["type"] == "origin_choice"]  # where the act starts is no part of what the save costs
        base[0]["on_fail"] = [*base[0]["on_fail"], *(row for row in extra if row not in where)]
        return [*where, *base]
    return [*base, *extra]


_FEET = {"movement": "distance_ft", "rider_step": "distance_ft", "speed": "flat", "shield_face": "width_ft", "zone": "leash_ft",
         "move_typed_area": "distance_ft", "origin_choice": "moves_ft", "reaction_teleport": "distance_ft", "teleport": "distance_ft"}  # the feet an upgrade's "plus_ft" adds to


def of_level(node: Any, cl: int) -> Any:
    """A record without the options, answers and buttons its owner's level does not give yet (their "min_cl")."""
    if isinstance(node, list):
        return [of_level(row, cl) for row in node]
    if not isinstance(node, dict):
        return node
    return {key: of_level([row for row in value if not isinstance(row, dict) or cl >= (row.get("min_cl") or 0)]
                          if key in ("options", "answers", "while_active") and isinstance(value, list) else value, cl) for key, value in node.items()}


_DICE = (4, 6, 8, 10, 12)


def _rolled(damage: dict[str, Any], step: int = 0, dice: int = 0, each: int = 0) -> None:
    """This damage with dice so many sizes bigger or smaller, so many more of them, and so much more for each die."""
    size = lambda sides: _DICE[max(0, min(4, _DICE.index(sides) + step))]
    if damage.get("dice"):
        damage["dice"] = {"count": damage["dice"]["count"] + dice, "sides": size(damage["dice"]["sides"])}
    if damage.get("dice_by_cl"):
        damage["dice_by_cl"] = [[low, high, count + dice, size(sides)] for low, high, count, sides in damage["dice_by_cl"]]
    if each:
        damage["flat_by_cl"] = [[low, high, count * each] for low, high, count, _ in damage.get("dice_by_cl") or [(1, 40, damage["dice"]["count"], 0)]]


def _without(rows: list[Any], kinds: list[str]) -> list[Any]:
    """Drop these types, or named choices (``option:label``), however deep they lie."""
    return [{key: _without(value, kinds) if isinstance(value, list) else value for key, value in row.items()} if isinstance(row, dict) else row
            for row in rows if not (isinstance(row, dict) and (row.get("type") in kinds or "option:" + str(row.get("label")) in kinds))]


def _listed(states: str | list[str] | None) -> list[str]:
    return [states] if isinstance(states, str) else list(states or [])


def _weight(dice: dict[str, Any] | None) -> int:
    """Twice what these dice roll on average, to compare damage."""
    return dice["count"] * (dice["sides"] + 1) if dice else 0


def at_least(effects: list[dict[str, Any]], least: dict[str, Any]) -> None:
    """The greatest damage these rows roll becomes at least these dice, or only these dice with ``exact``."""
    most = max((row for row in _every_row([effects]) if row.get("type") == "damage"), key=lambda row: _weight(row.get("dice")), default=None)
    if most and (least.get("exact") or _weight(most.get("dice")) < _weight(least)):
        most.pop("dice_by_cl", None)
        most["dice"] = dict(least)
        if most["dice"].pop("exact", False):
            most.pop("formula", None)
            most.pop("flat", None)


def _grown(record: dict[str, Any], way: dict[str, Any], more: dict[str, Any]) -> dict[str, Any]:
    """A button of the ability once more: "farther" feet of range (or of its line or cone), "wider" feet of area, for "cp" more, with
    "effects" besides. "needs" (a state) and "one_a_turn" (whose use of the turn it takes, a Path's discount too) say when it is offered."""
    reach, area, cost = ((way if way.get(part) else record).get(part) for part in ("range", "area", "cost"))
    feet = (reach or {}).get("feet") or 0
    longer = more.get("farther", 0) if area and area.get("shape") in ("line", "cone") and area["size_ft"] >= feet else 0
    if feet and more.get("farther"):
        reach = {**reach, "feet": feet + more["farther"], "feet_by_cl": [[low, high, own + more["farther"]] for low, high, own in reach.get("feet_by_cl") or []] or None}
    if plus := longer + more.get("wider", 0):
        area = {**area, "size_ft": area["size_ft"] + plus, "size_ft_by_cl": [[low, high, own + plus] for low, high, own in area.get("size_ft_by_cl") or []] or None}
    if more.get("cp"):
        cost = [[{**price, "amount": price["amount"] + more["cp"]} for price in prices] for prices in cost or [[{"resource": "cp", "amount": 0}]]]
    effects = [*copy.deepcopy(way["effects"]), *copy.deepcopy(more.get("effects") or [])]
    if more.get("per_extra_target"):
        for row in _every_row([effects]):
            if row.get("type") == "damage":
                row["per_extra_target"] = True
    return {**way, "grown": True, "range": reach, "area": area, "cost": cost,
            **{key: more[key] for key in ("needs", "one_a_turn", "economy") if key in more}, "label": more["label"] if way["label"] == "Usual" else f"{way['label']}: {more['label']}",
            "effects": effects}


def upgraded(ids: list[str], mechanics: dict[str, Any], cl: int) -> dict[str, Any]:
    """The records with every owned upgrade built in. An ability's ``upgrades`` rows each name the abilities they change
    ("of") and how: "plus" adds to the ability's own amount (its first one, or what it adds to a d20), "plus_ft" to the
    distance it moves, the Speed it gives or its Shield Face's width ("plus_ft_to": only of effects of these types), "plus_range_ft" to its range (also to a modifier’s range by level), "zone", "attack" and "shield_face" what its area, its attack or its Shield Face has besides ("rows": the same for its effects of any other type, by type), "effects" adds effects ("first": before its own), "options" adds buttons that do the ability with one more
    thing each, "numbers" adds to its own attack roll or save DC ({"save_dc": 1}), "modifier" adds effects to what it adds to the attack it hangs on, "modifier_options" adds choices to it, "answers" adds answers, "to_answers" adds effects to those it has (by name; "*": to all), "to_events" to what its own triggers do ("before_events" before that; "for_event" only for this event, or one of these, "for_event_of" limits those and "rows" to triggers naming this source), "prepare" changes the attack it prepares (combat/prepared_attack.py), "checks" adds skills its check may use, "plus_uses" how many rolls its "next" mode covers, "two_at_once" a button (its "label" and "cost") for two different ones of its free buttons that harm nobody, "damage_types" adds types its damage may be, "plus_picks" how many talents its menu gives, "rewrite" changes the d20 it rewrites (combat/d20_rewrite.py), "wall" changes the walls it raises (their fields; "object": of its AC and hit points, "plus": {"hp": "2*cl"} adds to those), "by_label" adds to every button, answer or choice of a menu in it with that word in its label ("": to every button; "before" and after its "effects", and what a failed or a
    passed save does), "or_pays" lets another pool pay what costs Cultivation Points ("stamina"), "needs" states of combat/event_filters.py its user must be in (on follow-up attacks, "wielding" tests the weapon used), "at_most_ft" the farthest it reaches, "aim" whom it may choose (words of its target), "drop" the types of effects or "option:<label>" choices it
    no longer has, "damage" its dice ("step" sizes bigger or smaller, "dice" more of them, "each" so much more for every die, "at_least" what the greatest damage of every use has at least) and types ("types" in place of its own), and "set" replaces parts of the record (its range, cost, use limit ...). "from_cl" is the level it
    starts at, "before_cl" the level it ends at. "lend" gives a group of answers or events a borrower (e.g. {"guard": {"lent_to": "ward"}}).
    Set "lent_to" to {"requires": states, "price": {"resource_id": ..., "amount": 2}} to lend that price's buttons and the answers once per round at the owner's expense.
    A named answer passes its "by_label" effects to each option and its d20 rewrite of the same name; "options" adds choices to a named menu.
    "attack_targets" ({"count": 1, "range_ft": "reach"}): pick the attack’s targets after the preliminary effects.
    "change" replaces fields ("set") or one effect with a list of effects ("replace") wherever "match" fits, including inside modifiers and choices.
    "instead" offers an "option" in place of an effect whose fields match "match"; "set" appends that effect with the given changes.
    A modifier with "ignores_half_cover" grants that property to the modified button.
    "grown" offers every button a second time, farther or wider (_grown).
    ``set.per_arrival`` adds a step and reduction per arriving ally when a Reaction commits.
    A Reaction’s ``set.cost_credit`` maps a resource id to a held amount credited before payment.
    An added {"type": "same_effects", "of": "itself"} stands for the button's own effects ("one more ally")."""
    from .effect_cover import walls_of

    changed: dict[str, Any] = {}
    walls: list[tuple[str, dict[str, Any]]] = []
    buttons: dict[str, list[dict[str, Any]]] = {}
    owned = [{**upgrade, "by": key} for key in ids for upgrade in (mechanics.get(key) or {}).get("upgrades") or []
             if upgrade.get("from_cl", 0) <= cl < upgrade.get("before_cl", 41) and not upgrade.get("while")  # those: while_active
             and set(upgrade.get("beside") or ()) <= set(ids)  # "if you already know ...": only with these abilities too
             and (not upgrade.get("path") or any(own.startswith(upgrade["path"] + ".") for own in ids))  # only for who walks this Path
             and upgrade.get("pick") in (None, *str(mechanics[key].get("picked")).split("+"))]  # only for the choices the character made
    # What replaces a part of an ability comes first, so whatever adds to that part adds to the new one.
    for target, upgrade in sorted(((target, upgrade) for upgrade in owned for target in upgrade["of"] if target in ids), key=lambda row: "set" not in row[1]):
        upgrade = copy.deepcopy(upgrade)  # its rows become this ability's own, which later upgrades change
        record = changed.setdefault(target, copy.deepcopy(mechanics[target]))
        changes = upgrade.get("set") or {}
        if changes.get("area"):  # "the area becomes 20 feet": the rest of the ability's area stays its own
            changes["area"] = {**(record.get("area") or {}), **changes["area"]}
        record.update(changes)
        if contest := upgrade.get("contest_from"):
            attempt = copy.deepcopy(mechanics[contest]["options"][0]["effects"])
            won = attempt[-1]["on_success"]
            won.extend(upgrade["after_win"])
            won.extend(copy.deepcopy(mechanics[upgrade["win_from"]]["effects"][-1]["on_success"]))
            options = [{"label": ": ".join(filter(None, (mechanics[k]["name"], way.get("label")))), "effects": copy.deepcopy(way["effects"])} for k in ids
                       if (mod := (mechanics.get(k) or {}).get("modifier")) and mod.get("group") == upgrade["choose_modifier"]
                       for way in mod.get("options") or [mod]]
            if options:
                won.append({"type": "choose_effects", "name": upgrade["choose_modifier"], "count": 1, "options": options})
            record["effects"].extend(attempt)
        # An ability that is paid for in answer to an event does its act there.
        act = record["effects"][0] if record.get("effects") and record["effects"][0].get("costs") else record
        if upgrade.get("plus"):
            record["plus"] = [*record.get("plus", []), upgrade["plus"]]
            for effects in [option["effects"] for option in record.get("options") or [] if "effects" in option] or [act["effects"]]:
                amount = next((effect for effect in effects if effect["type"] in _AMOUNTS), None)
                if amount and amount.get("parts"):
                    amount["parts"].append({"formula": upgrade["plus"]})
                elif amount:
                    amount["formula"] = f"{amount['formula']}+{upgrade['plus']}" if amount.get("formula") not in (None, "none") else upgrade["plus"]
        if pay := upgrade.get("pay_with_areas"):
            # Each area replaces one point. Spending the place aimed at also changes the price and roll.
            price, = record["cost"]
            name = pay["area"]
            points = next(p for p in price if p["resource"] == pay["replaces"])
            record["options"] = [{"label": "Usual", "effects": record["effects"]}]
            for count in range(1, points["amount"] + 1):
                for land in (False, True):
                    cost = [{**p, "amount": p["amount"] - (count if p is points else 0)}
                            for p in price if not (land and p["resource"] == pay["waive"] or p is points and count == p["amount"])]
                    effects = copy.deepcopy(record["effects"])
                    if land:
                        next(e for e in _walk(effects) if e["type"] == "damage")["dice"] = pay["landing_dice"]
                    record["options"].append({"label": f"{'Land' if land else 'Spend'} · {count} {name}",
                        "cost": [cost] if cost else [], "needs": [f"standing {count} {name}"],
                        "area": {**record["area"], **({"on_own": name} if land else {})},
                        "effects": [{"type": "end_areas", "own": name, "count": count, "at_aim": land}, *effects]})
            record["effects"] = []
        if pay := upgrade.get("or_pays"):
            old, new, once = (pay.get("replaces", "cp"), pay["with"], pay.get("one_a_turn")) if isinstance(pay, dict) else ("cp", pay, None)
            for part in [part for part in (record, *(record.get("options") or [])) if part.get("cost")]:
                added = [[{**price, "resource": new} if price["resource"] == old else price for price in way]
                         for way in part["cost"] if any(price["resource"] == old for price in way)]
                if once and added:
                    part["way_once"] = {**(part.get("way_once") or {}), **{len(part["cost"]) + i: once for i in range(len(added))}}
                part["cost"] = [*part["cost"], *added]
        if upgrade.get("needs"):
            record["activation"]["needs"] = [*_listed(record["activation"].get("needs")), *_listed(upgrade["needs"])]
            for state in _listed(upgrade["needs"]):
                if state.startswith("wielding "):
                    for trigger in record.get("effects") or ():
                        if trigger.get("weapon") and trigger.get("by") == "self":
                            trigger["with"] = state[9:].split(",")
        if upgrade.get("at_most_ft"):
            for part in (record, *(record.get("options") or [])):
                if far(part.get("range"), upgrade["at_most_ft"]):
                    part["range"] = {"kind": "feet", "feet": upgrade["at_most_ft"]}
        if upgrade.get("aim"):
            for part in (record, *(option for option in record.get("options") or [] if option.get("target"))):
                part["target"] = {**(part.get("target") or {}), **upgrade["aim"]}
        if upgrade.get("drop"):
            for part, own in [(part, own) for part in (record, *(record.get("options") or []), record.get("modifier") or {}) for own in ("effects", "options") if part.get(own)]:
                part[own] = _without(part[own], upgrade["drop"])
        if upgrade.get("damage"):
            for row in _every_row([record.get(part) for part in ("effects", "options", "modifier", "answers", "attack")]):
                if row.get("type") in ("damage", "extra_damage"):
                    _rolled(row, **{word: upgrade["damage"].get(word, 0) for word in ("step", "dice", "each")})
                    if row.get("damage_types") and upgrade["damage"].get("types"):
                        row["damage_types"] = upgrade["damage"]["types"]
        if least := (upgrade.get("damage") or {}).get("at_least"):
            for part in [*([option for option in record.get("options") or [] if option.get("effects")] or [record]), *(record.get("answers") or [])]:
                at_least(part["effects"], least)
        for number, more in (upgrade.get("numbers") or {}).items():
            record["more_numbers"] = {**record.get("more_numbers", {}), number: record.get("more_numbers", {}).get(number, 0) + more}
        if upgrade.get("rewrite"):
            record["rewrite"] = [*record.get("rewrite", []), upgrade["rewrite"]]
        if upgrade.get("plus_ft"):
            for effects in [option["effects"] for option in record.get("options") or []] or [record["effects"]]:
                feet = next((effect for effect in effects if effect["type"] in upgrade.get("plus_ft_to", _FEET)), None)
                if feet:
                    feet[_FEET[feet["type"]]] += upgrade["plus_ft"]
        if upgrade.get("plus_range_ft"):
            for reach in [part["range"] for part in (record, *(record.get("options") or [])) if (part.get("range") or {}).get("feet")]:
                reach["feet"] += upgrade["plus_range_ft"]
                reach["feet_by_cl"] = [[low, high, feet + upgrade["plus_range_ft"]] for low, high, feet in reach.get("feet_by_cl") or []] or None
            for key in ("range_ft_by_cl", "add_range_ft_by_cl"):
                for band in (record.get("modifier") or {}).get(key) or ():
                    band[2] += upgrade["plus_range_ft"]
            for event in record["activation"].get("trigger_events") or []:  # what a Reaction answers is as far away
                if event.get("range_ft"):
                    event["range_ft"] += upgrade["plus_range_ft"]
        for row in _walk([*record["effects"], *(record.get("options") or [])]) if upgrade.get("damage_types") else ():
            if row.get("type") == "damage":
                row["damage_types"] = [*row["damage_types"], *(kind for kind in upgrade["damage_types"] if kind not in row["damage_types"])]
        if upgrade.get("attack_targets"):
            act["effects"] = [{"type": "extra_targets", **upgrade["attack_targets"], "effects": [e]} if e["type"] == "attack" else e for e in act["effects"]]
        added = upgrade.get("effects") or []
        act["effects"] = [*(upgrade.get("first") or []), *act["effects"], *added]
        if upgrade.get("paired_while"):
            record["modifier"] = {**record["modifier"], "paired_while": upgrade["paired_while"]}
        if upgrade.get("paired_joined"):
            record["modifier"] = {**record["modifier"], "paired_joined": True}
        if upgrade.get("modifier"):
            record["modifier"] = {**record["modifier"], "effects": [*(record["modifier"].get("effects") or []), *upgrade["modifier"]]}
        for option in record.get("options") or []:  # a button does its own effects only, so it takes the added ones too
            if "effects" in option:
                option["effects"] = [*option["effects"], *(copy.deepcopy(row) for row in added if row["type"] != "on_event")]
        if upgrade.get("plus_uses"):  # "covers two checks instead of one": more of the ability's "next" rolls
            rows = [*(record.get("options") or []), *record["effects"]]
            rows += [option for row in _walk(rows) for option in row.get("options") or []]
            for effect in _walk(rows):
                if (effect.get("roll_target") or {}).get("next"):
                    effect["uses"] = effect.get("uses", 1) + upgrade["plus_uses"]
        if upgrade.get("turns"):  # "last two full rounds instead of one": what lasts until somebody's next turn
            from .typed_executor import _turn_edge

            for row in _walk([*record["effects"], *((record.get("modifier") or {}).get("effects") or [])]):
                if row.get("type") and _turn_edge(row):
                    row["turns"] = upgrade["turns"]
        if upgrade.get("modifier_options"):
            record["modifier"] = {**record["modifier"], "options": [*record["modifier"]["options"], *upgrade["modifier_options"]]}
        if upgrade.get("plus_picks"):  # "two of them at once": more of the talents its menu offers, or of the choices of the "menu" with this name
            for row in _walk(record["effects"]):
                if row.get("type") == "choose_effects" and (row.get("riders") or row["name"] == upgrade.get("menu")):
                    row["count"] += upgrade["plus_picks"]
        if upgrade.get("prepare"):
            for row in _walk(record["effects"]):
                if row.get("type") == "prepare_attack":
                    row["more"] = [*row.get("more", []), upgrade["prepare"]]
        if upgrade.get("answers"):
            record["answers"] = [*(record.get("answers") or []), *upgrade["answers"]]
        for answer in record.get("answers") or [] if upgrade.get("to_answers") else ():
            answer["effects"] = [*answer["effects"], *upgrade["to_answers"].get(answer.get("name"), []), *upgrade["to_answers"].get("*", [])]
        for row in record["effects"]:  # "when <that ability> grants ...": it rides its trigger, before or after what that does
            if row["type"] == "on_event" and (not upgrade.get("for_event") or row["event"] in _listed(upgrade["for_event"])) \
                    and (not upgrade.get("for_event_of") or upgrade["for_event_of"] in row.get("of", ())):
                row["effects"] = [*upgrade.get("before_events", ()), *row["effects"], *upgrade.get("to_events", ())]
        for row in [*record["effects"], *(record.get("answers") or [])] if upgrade.get("lend") else ():
            row.update(upgrade["lend"].get(row.get("group") or row.get("once_group"), {}))
        if upgrade.get("wall"):
            walls.append((target, upgrade["wall"]))
        if upgrade.get("checks"):
            for effect in _walk([*(record.get("options") or []), *record["effects"]]):
                if effect.get("actor_check"):
                    effect["actor_check"]["options"].extend(upgrade["checks"])
        if upgrade.get("options"):
            buttons.setdefault(target, []).extend({**option, "from": upgrade["by"]} for option in upgrade["options"])
    for target, options in buttons.items():
        record = changed[target]
        standing = [row for row in record["effects"] if row["type"] == "on_event"]
        act = [row for row in record["effects"] if row["type"] != "on_event"]
        has = {option["label"] for option in record.get("options") or []}  # one it offers already is not offered twice
        again = [option for option in options if option["label"] == "Usual"][1:]  # nor is the plain act, whoever keeps it beside its own ways
        record["options"] = [*(record.get("options") or []), *({**option, "effects": _joined(act, option["effects"])} for option in options if option["label"] not in has and option not in again)]
        record["effects"] = standing  # every button does all of the act; what answers an event stays the record's own
    for target, record in changed.items():
        grown = [upgrade["grown"] for upgrade in owned if upgrade.get("grown") and target in upgrade["of"]]
        if not grown:
            continue
        ways = record.get("options") or [{"label": "Usual", "effects": [row for row in record["effects"] if row["type"] != "on_event"]}]
        record["options"] = [*ways, *(_grown(record, way, more) for more in grown for way in ways)]
        record["effects"] = [row for row in record["effects"] if row["type"] == "on_event"]
    for target, two in ((target, upgrade["two_at_once"]) for upgrade in owned if upgrade.get("two_at_once") for target in upgrade["of"] if target in ids):
        ways = [option for option in changed[target]["options"] if not option.get("cost") and not any(row.get("type") == "save" for row in _walk(option["effects"]))]
        if len(ways) > 1:
            changed[target]["options"].append({**two, "effects": [{"type": "choose_effects", "name": two["label"], "count": 2,
                **{key: two[key] for key in ("exchangeable", "minutes_by_label") if key in two}, "options": [
                {"label": option["label"], "effects": copy.deepcopy(option["effects"])} for option in ways]}]})
    for target, upgrade in ((target, upgrade) for upgrade in owned for target in upgrade["of"] if target in ids):
        for part, words in {**{part: upgrade.get(part) or {} for part in ("zone", "attack", "shield_face")}, **(upgrade.get("rows") or {})}.items():
            # last: every button the others added makes the changed area, attack or Face too, as does each choice of a menu and what a zone
            # does. A list gets longer; a table by level is replaced; of two numbers "at_once" the greater counts.
            if not words:
                continue
            parts = [changed[target].get(key) for key in ("effects", "options", "while_active", "answers")]
            if source := upgrade.get("for_event_of"):
                parts = [r for r in changed[target]["effects"] if r["type"] == "on_event" and source in r.get("of", ())]
            for effect in list(_every_row(parts)):
                if effect.get("type") == part:
                    for key, more in words.items():
                        if key == "at_once" and isinstance(more, int) and effect.get(key, 0) > more:
                            continue
                        value = copy.deepcopy(more)
                        if key == "profile":
                            value = {**effect.get(key, {}), **value}
                        elif isinstance(more, list) and not isinstance(more[0], list):
                            value = [*(effect.get(key) or []), *value]
                        effect[key] = value
        if change := upgrade.get("change"):
            match = change["match"].items()
            for row in _every_row(changed[target]):
                if "replace" in change or change.get("unwrap") or change.get("before"):
                    for effects in row.values():
                        if isinstance(effects, list):
                            for index in reversed(range(len(effects))):
                                effect = effects[index]
                                if isinstance(effect, dict) and match <= effect.items():
                                    if change.get("before"):
                                        effects[index:index] = copy.deepcopy(change["before"])
                                    else:
                                        effects[index:index+1] = effect["effects"] if change.get("unwrap") else copy.deepcopy(change["replace"])
                elif match <= row.items():
                    row.update(copy.deepcopy(change["set"]))
        if swap := upgrade.get("instead"):
            parts = [changed[target].get(part) for part in ("effects", "options", "answers", "while_active")]
            for effect in list(_every_row(parts)):
                if all(effect.get(key) == value for key, value in swap["match"].items()):
                    usual = dict(effect)
                    option = copy.deepcopy(swap["option"])
                    if swap.get("set"):
                        option["effects"].append({**usual, **swap["set"]})
                    effect.clear()
                    effect.update(type="choose_effects", name=swap["name"], count=1, allow_decline=True,
                                  options=[option], otherwise=[usual])
        for word, more in (upgrade.get("by_label") or {}).items():
            menus = [changed[target], *(_every_row([changed[target].get(part) for part in ("effects", "options")]) if word else ())]  # "": every button
            answers = [answer for part in ("answers", "while_active") if word for answer in changed[target].get(part) or [] if word in answer.get("name", "")]
            for answer in answers:
                changed[target].setdefault("rewrite", []).append({"for": {"name": answer["name"]},
                                                                  "before": more.get("before", []), "then": {"always": more.get("effects", [])}})
            if more.get("options"):
                for menu in _every_row(changed[target]):
                    if menu.get("type") == "choose_effects" and word == menu["name"]:
                        menu["options"].extend(copy.deepcopy(more["options"]))
            for option in [*(part for answer in answers for part in answer.get("options") or [answer]),
                           *(option for row in menus for option in row.get("options") or [] if "effects" in option and word in (option.get("label") or option.get("name") or ""))]:
                if "effects" in option:
                    turns = [tick for row in _walk(option["effects"]) for tick in row.get("turn_start_effects") or []]
                    for save in [row for row in _walk([*option["effects"], *turns]) if row.get("type") == "save" and word in row.get("label", word)]:
                        for outcome in ("on_fail", "on_success"):
                            save[outcome] = [*(save.get(outcome) or []), *copy.deepcopy(more.get(outcome) or [])]
                    option["effects"] = [*copy.deepcopy(more.get("before") or []), *option["effects"], *copy.deepcopy(more.get("effects") or [])]
    for record in changed.values():
        for option in [*(option for option in record.get("options") or [] if "effects" in option), record]:
            itself = [row for row in option["effects"] if '"itself"' not in json.dumps(row)]
            for row in _walk(option["effects"]):
                if row.get("effects") == [{"type": "same_effects", "of": "itself"}]:
                    row["effects"] = copy.deepcopy(itself)
    for target, change in walls:  # after the added buttons: theirs are the same wall
        for wall in walls_of([changed[target]["effects"], changed[target].get("options") or []]):
            solid = {**wall["object"], **(change.get("object") or {})}
            solid.update({number: f"{solid[number]}+{more}" for number, more in (change.get("plus") or {}).items()})
            wall.update({key: value for key, value in change.items() if key != "plus"}, object=solid)
    return {**mechanics, **changed} if changed else mechanics


def with_added(ids: list[str], mechanics: dict[str, Any], cl: int) -> dict[str, Any]:
    """The owned records with every choice among another ability's options filled in ("apply two Fray options": {"type":
    "choose_effects", "added_to": <id>}): what the owned talents add to that ability as options, each with the talent's name as its
    ``family`` (a menu's ``families_of`` lists those). ``lasting`` replaces Concentration as how long they last. ``owned`` offers
    instead each of those abilities the character has, by its own effects ("up to three different formulae"). Any row ``only_with``
    an ability (a build choice's part: "Kitsune: ...") is there only for a character that has it."""
    def among(target: str, lasting: Any) -> list[dict[str, Any]]:
        rows = [{"label": option["label"], "effects": option["effects"], "family": mechanics[key]["name"]}
                for key in ids for upgrade in (mechanics.get(key) or {}).get("upgrades") or []
                if target in upgrade["of"] and cl >= upgrade.get("from_cl", 0) and not upgrade.get("while")
                for option in upgrade.get("options") or [] if option["effects"] and not option.get("cost") and '"added_to"' not in json.dumps(option)]
        text = json.dumps(rows)
        for written in ('"duration": ', '"duration": {"kind": '):  # an effect's, and a mark's; the word means a roll elsewhere
            text = text.replace(f'{written}"concentration"', written + json.dumps(lasting)) if lasting else text
        return json.loads(text)

    def fill(node: Any) -> Any:
        if isinstance(node, list):
            return [fill(row) for row in node if not isinstance(row, dict) or row.get("only_with") in (None, *ids)]
        if not isinstance(node, dict):
            return node
        node = {key: fill(value) for key, value in node.items()}
        if node.get("added_to"):
            node["options"] = among(node["added_to"], node.get("lasting"))
        if node.get("owned"):
            node["options"] = [*(node.get("options") or []),
                               *({"label": mechanics[key]["name"], "effects": copy.deepcopy(mechanics[key]["effects"])} for key in node["owned"] if key in ids)]
        if node.get("families_of"):
            node["options"] = list(dict.fromkeys(row["family"] for target in node["families_of"] for row in among(target, None)))
            node["default"] = node["options"][:1]
        return node

    return {**mechanics, **{key: fill(mechanics[key]) for key in ids
                          if any(word in json.dumps(mechanics.get(key) or {}, default=str) for word in ('"added_to"', '"owned"', '"only_with"'))}}


def _form_strike(effects: list[dict[str, Any]], strike: dict[str, Any]) -> list[dict[str, Any]]:
    """An ability's effects with the damage a form gives it ("Shadow Bolt deals 5d10 + key mod"): its ``dice`` and ``damage_types``,
    what a hit or a failed save does besides (``on_hit``), what applies to the whole of it (``effects``), how many ``attacks`` it
    makes and how many ``targets`` it takes (``within_ft``: of the first)."""
    effects = copy.deepcopy(effects)
    struck = next((row for row in _walk(effects) if row.get("type") in ("attack", "save")), None)
    damage = next((row for row in _walk(effects) if row.get("type") == "damage"), None)
    if not struck and not damage:
        return effects  # a choice that deals none
    hit = struck["on_hit" if struck["type"] == "attack" else "on_fail"] if struck else effects
    if strike.get("dice"):
        if damage is None:
            hit.insert(0, damage := {"type": "damage", "applies_to": "target"})
        damage.pop("dice_by_cl", None)
        damage.update(dice=dict(zip(("count", "sides"), strike["dice"])), formula="key_ability_modifier",
                      damage_types=strike.get("damage_types") or damage["damage_types"])
    hit.extend(copy.deepcopy(strike.get("on_hit") or []))
    if strike.get("attacks"):
        struck["count"] = strike["attacks"]
    if strike.get("targets"):
        near = strike.get("within_ft")  # the second creature is measured from the first, which is struck as usual
        at = effects.index(struck)
        effects[at:at + 1] = [*([struck] if near else []), {
            "type": "extra_targets", "count": strike["targets"] - bool(near), "who": "hostile", "prefer": "all_hostile", "effects": [copy.deepcopy(struck)],
            **({"within_ft_of_first": near, "range_from_user": False} if near else {})}]
    return [*copy.deepcopy(strike.get("effects") or []), *effects]


def with_picks(ids: list[str], mechanics: dict[str, Any], sheet: dict[str, Any]) -> dict[str, Any]:
    """The owned records with "$pick" ("$PICK" in capitals) and what that choice grants ("$bloodline_affinity") filled in: what the character chose for this ability on the sheet
    (rules/feature_build_choices.json), or for the one ``pick_of`` names."""
    from character_creation.feature_choices import contracts, fill, known

    filled = {}
    for key in ids:
        record = mechanics.get(key) or {}
        asked = record.get("pick_of") or key
        if asked in contracts():
            pick = known(sheet, asked, ids)
            option = next((o for o in contracts()[asked]["options"] if o["id"] == pick), {})
            filled[key] = own = {**fill(record, pick, option.get("grants")), "picked": pick}
            if record.get("options") and not own["options"]:  # this choice gives no button of its own, only its answers
                own.update(cost=None, activation={**own["activation"], "economy": "passive"})
    return {**mechanics, **filled}


def while_active(ids: list[str], mechanics: dict[str, Any], cl: int) -> tuple[list[str], dict[str, Any]]:
    """The owned abilities with what an ability offers only while it runs beside them.

    Each ``while_active`` row is an ability of its own ("while active, as your Action ..."): the ``state`` it needs on its user, its
    ``name``, and its own economy, cost, range, area, limit and effects (``activation``: when it answers something; ``same_use``: it spends the use of the ability it belongs to). An owned ability a form makes free or quicker is
    ``free_use`` (turn_uses) instead. An ``upgrades`` row with ``while`` changes an owned ability only in that state: the state
    offers the changed one (including a button like "feature+step"; ``strike``: _form_strike, and every word of upgraded) in place of the usual one."""
    beside: dict[str, Any] = {}
    changed: dict[str, Any] = {}
    for key in ids:
        for row in (mechanics.get(key) or {}).get("while_active") or []:
            beside[f"{key}+{re.sub('[^a-z0-9]+', '_', row['name'].lower())}"] = {
                **mechanics[key], **dict.fromkeys(("cost", "use_limit", "range", "area", "target", "options", "upgrades", "answers", "while_active", "unless_state")),
                "effects": [], "duration": {"kind": "instant"}, "part_of": key, **row, "activation": {"economy": row["economy"], "button": row["economy"] == "no_action", **(row.get("activation") or {})}}
    mechanics = {**mechanics, **beside}
    for key in ids:
        for row in (mechanics.get(key) or {}).get("upgrades") or []:
            for target in row["of"] if row.get("while") else ():
                if target not in ids and target not in beside:
                    continue
                usual = mechanics[target]
                form = {**usual, "effects": [effect for effect in usual.get("effects") or [] if effect.get("type") != "on_event"]}  # standing rules stay the usual one's
                parts = {target: {**form, "upgrades": []}}
                parts[key] = {**parts.get(key, {}), "upgrades": [{**row, "of": [target], "while": None}]}  # a form may change the ability it is part of
                own = {**upgraded([target, key], parts, cl)[target],
                       "form_of": target, "state": row["while"]}
                if row.get("strike"):
                    own.update(effects=_form_strike(own["effects"], row["strike"]), options=[
                        {**option, "effects": _form_strike(option["effects"], row["strike"])} for option in usual.get("options") or []] or None)
                beside[f"{target}+{row['while']}"] = own
                changed[target] = {**usual, "unless_state": "|".join(filter(None, (changed.get(target, {}).get("unless_state"), row["while"])))}
    return [*ids, *beside], {**mechanics, **beside, **changed}


_ACTING_PARTS = ("effects", "options", "answers", "modifier", "rewrite", "substitute")


REVERSE = {"away": "toward", "push": "pull", "left": "right", "inward": "outward", "away_from_area": "toward_area"}
REVERSE.update({v: k for k, v in REVERSE.items()})
DIRECTION_FIELDS = ("direction", "wind_direction", "safe_side")


def _every_row(value: Any):
    """Every row anywhere in a part of a record, its menus' choices included."""
    if isinstance(value, dict):
        yield value
        value = value.values()
    elif not isinstance(value, list):
        return
    for inner in value:
        if isinstance(inner, (dict, list)):
            yield from _every_row(inner)


def _named_part(ref: dict[str, Any], mechanics: dict[str, Any]) -> Any:
    """What {"part_of": <id>, "part": ["area", "size_ft"], "plus": 30} names: that part of the other ability's record, and so much more."""
    value = mechanics[ref["part_of"]]
    for name in ref["part"]:
        value = value[name]
    return value + ref["plus"] if "plus" in ref else value


def _technique_arts(sheet: dict[str, Any]) -> set[str]:
    """The arts that somebody's techniques are made of, forged or out of a manual. They need not own them."""
    from . import immortal, manuals

    taught = [manuals.techniques(sheet)[key] for key in manuals.learned(sheet)]
    forged = [row for technique in immortal.techniques(sheet) for row in (technique["primary_aspect_effect"], *(technique.get("secondary_aspect_effects") or ()))]
    return {*(part for design in taught for part in (design["base"], *design.get("with", ()))), *(row["talent_id"] for row in forged)}


def with_parts(node: Any, mechanics: dict[str, Any]) -> Any:
    """A printed record with what it takes from another one, or from another button of its own, written out (_named_part)."""
    if isinstance(node, list):
        return [with_parts(value, mechanics) for value in node]
    if not isinstance(node, dict):
        return node
    if "part_of" in node and "part" in node:
        return with_parts(_named_part(node, mechanics), mechanics)
    return {name: with_parts(value, mechanics) for name, value in node.items()}


def with_repeats(ids: list[str], mechanics: dict[str, Any]) -> dict[str, Any]:
    """The owned records with each {"type": "same_effects", "of": <id>} row filled in: all that the other ability does.
    ``option``: only what that choice or button of it does. ``fewer_dice``: with that many damage dice less, at least one ("reducing its damage by one die"),
    ``lend``: give its grants to the target for this long ("until_end_of_turn").
    ``at_least`` {"count": 34, "sides": 10}: its greatest damage has at least these.
    "override_if" runs a row with "set" changes (or just its nested effects with "unwrap") only on a target in the named "state".
    A value with "part_of" is that part of another ability's record (_named_part)."""
    def lessened(node: Any, by: int) -> Any:
        if isinstance(node, list):
            return [lessened(value, by) for value in node]
        if not isinstance(node, dict):
            return node
        node = {name: lessened(value, by) for name, value in node.items()}
        if node.get("type") == "damage" and node.get("dice"):
            node["dice"] = {**node["dice"], "count": max(1, node["dice"]["count"] - by)}
            if node.get("dice_by_cl"):
                node["dice_by_cl"] = [[low, high, max(1, count - by), sides] for low, high, count, sides in node["dice_by_cl"]]
        return node

    def fill(node: Any) -> Any:
        if isinstance(node, dict):
            if change := node.get("override_if"):
                ordinary = {k: fill(v) for k, v in node.items() if k != "override_if"}
                changed = ordinary["effects"] if change.get("unwrap") else [{**ordinary, **fill(change["set"])}]
                return {"type": "if_target_state", "states": [change["state"]], "effects": changed, "otherwise": [ordinary]}
            if "part_of" not in node:
                return {name: fill(value) for name, value in node.items()}
            return fill(_named_part(node, mechanics))
        if not isinstance(node, list):
            return node
        filled = []
        for row in node:
            if isinstance(row, dict) and row.get("type") == "same_effects" and "of" in row:  # without: a modifier's base ability
                other = copy.deepcopy(mechanics[row["of"]])
                rows = next(one["effects"] for one in _every_row([other.get("options"), other["effects"], other.get("while_active")])
                            if row["option"] in (one.get("label"), one.get("name")) and one.get("effects") is not None) if "option" in row else other["effects"] or [{"type": "choose_effects", "name": other["name"], "count": 1, "options": [
                    {"label": option["label"], "effects": option["effects"]} for option in other["options"]]}]
                for grant in _every_row(rows) if row.get("lend") else ():
                    if grant.get("applies_to") == "self":
                        grant.update(applies_to="target", duration=row["lend"])
                for kind, branch in (("attack", "on_hit"), ("save", "on_fail")):
                    if rider := row.get("add_" + branch):
                        for effect in rows:
                            if effect["type"] == kind:
                                effect[branch].extend(rider)
                filled += lessened(rows, row.get("fewer_dice", 0))
                if row.get("at_least"):
                    at_least(filled, row["at_least"])
            elif isinstance(row, dict) and row.get("type") == "area_talents":
                if options := area_talents(row["of"]):
                    filled.append({"type": "choose_effects", "name": row["name"], "count": 1, "allow_decline": True, "applies_to": "target", "options": options})
            else:
                filled.append(fill(row))
        return filled

    def area_talents(area: str) -> list[dict[str, Any]]:
        """What each owned talent does to a creature entering that area, for use outside it: what would last inside lasts a turn."""
        def outside(node: Any) -> Any:
            if isinstance(node, list):
                return [outside(value) for value in node]
            if not isinstance(node, dict):
                return node
            if (node.get("condition_data") or {}).get("lasts_inside"):
                node = {**node, "expires_on": "END_OF_HOLDER_NEXT_TURN", "condition_data": {k: v for k, v in node["condition_data"].items() if k != "lasts_inside"}}
            return {name: outside(value) for name, value in node.items()}

        found = []
        for key in ids:
            record = mechanics.get(key) or {}
            for row in record.get("effects") or []:
                spec = row.get("shape_spec") or {}
                effects = [effect for trigger in spec.get("triggers") or [] if "enter" in trigger["on"] for effect in outside(copy.deepcopy(trigger["effects"]))]
                if spec.get("zone") == area and effects:
                    found.append({"label": record["name"], "effects": effects, **({"cost": record["cost"]} if record.get("cost") else {})})
        return found

    changed = {}
    for key in ids:
        record = mechanics.get(key) or {}
        parts = {part: record[part] for part in (*_ACTING_PARTS, "area") if record.get(part)}
        if any(row.get("type") in ("same_effects", "area_talents") or "part_of" in row or "override_if" in row for row in _every_row(parts)):
            changed[key] = {**record, **fill(parts)}
    return {**mechanics, **changed}


def offer_riders(ids: list[str], mechanics: dict[str, Any], primary: str, pools: Any, foundation_resource: Any) -> tuple[dict[str, Any], set[str]]:
    """The records with every "apply one of these talents" choice filled in, and the talents offered there.

    ``repeat_rider`` maps a talent kind to extra targets and their ``ways`` of paying to repeat just the chosen rider.
    A ``choose_effects`` that names a kind of talent (``riders``: "Exploit") offers each owned talent of its Aspect that
    prints that kind, beside the options the choice prints itself (``offered_as``: where the print names the kind over a whole list), once per way of paying for it (``free``: at no cost). A talent that opens such a choice itself ("two different Exploits")
    is an option like any other, and its own choice leaves it out.

    One that names a tag of modifiers (``group``: "Exertion") offers each owned talent of its Aspect with that tag that acts once the
    blow has landed, each choice of a talent's own menu apart; those talents go on changing their ability as well, unless it
    is that ability which opens the choice ("apply 1 Response talent"). ``without`` leaves out talents that do not suit it."""
    offered: set[str] = set()

    def grouped(aspect: str, choice: dict[str, Any], skip: set[str]) -> list[dict[str, Any]]:
        group, options = choice["group"], []
        for key in ids:
            talent = mechanics.get(key) or {}
            modifier = talent.get("modifier") or {}
            if key in skip or talent.get("aspect_id") != aspect or group not in (*(talent.get("tags") or []), modifier.get("group")) \
                    or modifier.get("when") not in ("hit", "success") or key in (choice.get("without") or []):
                continue
            for index, entry in enumerate(modifier.get("options") or [{}]):
                way = {**modifier, **(entry.get("modifier") or {})}
                for number, costs, _words in [(0, [], "")] if choice.get("free") else _modifier_payments(way, [], primary, pools, foundation_resource):
                    options.append({"label": f"{key}:{index}:{number}", "rider": key, "costs": costs,
                                    "display_label": talent["name"] + (f": {entry['label']}" if entry else ""),
                                    "effects": fill(aspect, [*(way.get("effects") or []), *(entry.get("effects") or [])], skip | {key}),
                                    **({"while": way["user_requires_state"]} if way.get("user_requires_state") else {})})
        return sorted(options, key=lambda option: bool(option["costs"]))

    def fill(aspect: str, effects: Any, skip: set[str]) -> Any:
        effects = copy.deepcopy(effects)
        for row in list(_every_row(effects)):
            if row.get("type") == "choose_effects" and row.get("group"):
                row["options"] = grouped(row.get("aspect") or aspect, row, skip)
            elif row.get("type") == "choose_effects":  # an option that prints its own cost: once per way of paying it
                row["options"] = [{**option, "costs": costs} if option.get("cost") else option for option in row.get("options") or []
                                  for _number, costs, _words in (_modifier_payments(option, [], primary, pools, foundation_resource) if option.get("cost") else [(0, [], "")])]
            if row.get("type") != "choose_effects" or not row.get("riders"):
                continue
            row["options"] = list(row.get("options") or [])
            for key in ids:
                talent = mechanics.get(key) or {}
                if key in skip or talent.get("part_of") or talent.get("aspect_id") != aspect or not talent.get("effects") or row["riders"] not in talent.get("offered_as", talent.get("tags") or []):
                    continue
                offered.add(key)
                payments = [(0, [], "")] if row.get("free") else _modifier_payments({"cost": talent.get("cost")}, [], primary, pools, foundation_resource)
                for number, costs, _words in payments:
                    body = fill(aspect, talent["effects"], skip | {key})
                    if repeat := row.get("repeat_rider", {}).get(row["riders"]):
                        targets = dict(repeat)
                        extra = {"type": "paid_option", "name": targets["choice_name"], "ways": targets.pop("ways"), "effects": body}
                        body = [*body, {"type": "extra_targets", **targets, "effects": [extra]}]
                    row["options"].append({"label": f"{key}:{number}", "rider": key, "display_label": talent["name"], "costs": costs,
                                           "effects": body})
            row["options"].sort(key=lambda option: bool(option.get("costs")))  # what costs nothing first: nobody answering takes that
        return effects

    changed = {}
    for key in ids:
        record = mechanics.get(key) or {}
        filled = {part: fill(record["aspect_id"], record[part], {key}) for part in _ACTING_PARTS
                  if any(row.get("type") == "choose_effects" and (row.get("riders") or row.get("group") or any(option.get("cost") for option in row.get("options") or [])) for row in _every_row(record.get(part)))}
        if filled:
            changed[key] = {**record, **filled}
    for key, record in list(changed.items()):  # an ability's own talents act through the choice it opens, and only there
        chosen = {option["rider"] for part in _ACTING_PARTS for row in _every_row(record.get(part)) if row.get("type") == "choose_effects" and row.get("group") for option in row.get("options") or []}
        for talent in chosen:
            if ((mechanics[talent].get("modifier") or {}).get("targets") or []) == [record["name"]]:
                changed[talent] = {**changed.get(talent, mechanics[talent]), "modifier": None}
    return {**mechanics, **{key: row for key, row in changed.items() if key not in offered}}, offered


def _insight_record_ids(owner_sheet: dict[str, Any]) -> list[str]:
    """The Cultivation Insight records this character took, in the order they were gained.

    Used by :func:`compile_character` to decide which Insights contribute fight
    rows.  The printed rule (authority/typed_mechanics/rules_text.json,
    ``tianxia.path.*.feature.ability_score_improvement_or_cultivation_insight``)
    lets the character choose one Insight at each of CL4, CL8, CL12, CL16 and
    CL19 instead of a normal ability score increase, so the sheet records them in
    ``aspects_and_talents``:

    * ``cultivation_insight_record_ids`` -- the owner sheet's list of Insight
      records (written by character_sheet/service.py), and
    * ``cultivation_insight_occurrences[].insight_id`` -- the same records per
      level, when only the occurrence rows are present.

    Both are read so the list is the same whichever surface carries it.
    """
    block = owner_sheet.get("aspects_and_talents") or {}
    ids = [value for value in block.get("cultivation_insight_record_ids") or [] if isinstance(value, str)]
    for occurrence in block.get("cultivation_insight_occurrences") or []:
        if not isinstance(occurrence, dict):
            continue
        record_id = occurrence.get("insight_id") or occurrence.get("record_id")
        if isinstance(record_id, str) and record_id and record_id not in ids:
            ids.append(record_id)
    return ids


def _choose_pool(mechanic: dict[str, Any], action_id: str, primary: str, pools: Any,
                 powering: dict[str, str] | None) -> tuple[str, str | None]:
    """Which Path pool pays a generic CP cost, and the pool name to record as the player's choice
    when this ability is genuinely choosable (owner 2026-09-25, "Powering Path Records" / Q19):
    (1) a Path feature always uses its own Path; (4) otherwise, with more than one pool, the
    player's saved choice when it names an available pool, else the primary pool."""
    own_pool = PATH_POOLS.get(str(mechanic.get("path_id") or ""))
    if own_pool in pools:
        return own_pool, None
    if mechanic.get("aspect_id") and "nectar" in pools:
        pools = [pool for pool in pools if pool != "nectar"]
        primary = pools[0] if pools else "qi"
    if len(pools) > 1:
        chosen = powering.get(action_id) if powering and powering.get(action_id) in pools else primary
        return chosen, chosen
    return primary, None


# A printed use limit that a fight can enforce (once per fight; a saved state brought to a fight already exhausted only applies in roleplaying). A fight is one scene and shorter than a day, so every printed scene, combat,
# day, week and rest limit is the same thing in combat: one use per fight.  The authority keeps the printed text
# (the parser stores only the rest/day limits as keys and everything else as "text:..."; a reviewed override may
# carry a key such as once_per_scene), so this reads both forms.  "Once per target/creature per scene" is one use per
# creature per fight: the counter is widened and the creatures are listed by the per-target section at the end of this module.  Deliberately not matched, left to the GM as printed:
# once per realm/month/campaign arc/cultivation session/major processing scene, once per item per scene, once per
# spend/triggering hit, and Blood Mending's "per target, not per use".
_FIGHT_LIMIT = re.compile(r"\b(?:once|twice|pb times) per (?:(?:target|creature) per )?(?:scene|combat|fight|encounter|day|week|short rest|long rest)\b")


def _fight_limited(mechanic: dict[str, Any]) -> bool:
    limit = str(mechanic.get("use_limit") or "").lower().removeprefix("text:").replace("_", " ")
    return bool(_FIGHT_LIMIT.search(limit))


def _use_counter(resource_id: str, uses: int = 1) -> ResourceDefinition:
    """A per-fight counter: a resource that starts at 1, or at the Proficiency Bonus ("PB times per long rest").  Every actor's resources start from the template's
    ``initial`` values when the fight is made, so a use is fresh by default; a character carrying an already-exhausted
    use into a fight (roleplay only) would start this at 0."""
    return ResourceDefinition(resource_id=resource_id, initial=uses, maximum=uses)


def _uses_of(action_id: str, uses: int = 1) -> tuple[ResourceDefinition, tuple[str, int]]:
    """The per-fight counter for an ability and its 1-use cost."""
    counter = f"resource:uses.{action_id}"
    return _use_counter(counter, uses), (counter, 1)


def _one_way(mechanic: dict[str, Any], alternative: list[dict[str, Any]], primary: str, pb: int, action_id: str, pools: Any,
             powering: dict[str, str] | None, foundation_resource: dict[str, Any] | None) -> tuple[list[tuple[str, int]], str | None, list[str], list[dict[str, Any]]]:
    """One printed alternative of a cost as (what it costs, the pool the player may pick for its generic CP, the parts of it
    combat has no resource for, its parts whose amount is variable).

    A cost part may print a range instead of one amount -- "spend up to 3 Devoured Essence", "one or more Calamity Charges
    (up to PB)". It keeps ``amount`` (the printed minimum, what legality and the action's own payment use) and adds
    ``amount_max`` (a number) or ``amount_max_formula`` (a formula the executor already evaluates, such as "pb"). The
    returned variable row carries the resource, that minimum and cap, and the printed ``per_unit`` dice the extra units
    scale; ``_variable_spend_effects`` turns it into the one general spend effect.
    """
    costs: list[tuple[str, int]] = []
    unpaid: list[str] = []
    choice: str | None = None
    variable: list[dict[str, Any]] = []

    def note_variable(resource_id: str, minimum: int, part: dict[str, Any]) -> None:
        maximum, formula = part.get("amount_max"), part.get("amount_max_formula")
        if maximum is None and not formula:
            return
        variable.append({"resource_id": resource_id, "minimum": int(minimum),
                         "maximum": int(maximum) if maximum is not None else None,
                         "maximum_formula": formula,
                         "per_unit": copy.deepcopy(part.get("per_unit")) if part.get("per_unit") else None})

    for part in alternative:
        resource = part.get("resource")
        amount = part.get("amount") if part.get("amount") is not None else (pb if part.get("amount_formula") == "pb" else None)
        if resource == "cp":
            resource, picked = _choose_pool(mechanic, action_id, primary, pools, powering)
            choice = choice or picked
        # A Foundation feature's cost text collapses to one "text" part (e.g. "Spend 1
        # Mirror Trace" or "Spend 1 Mirror Trace + Reaction"); match the character's own
        # Foundation resource name in it instead (owner 2026-09-25).
        # Any other named resource (owner 2026-09-26: Edge Momentum, Devoured Essence...) is paid the same way,
        # whether the parser kept the cost as text or as its own resource key.
        named_cost = (_named_match(part.get("text") or f"{amount if amount is not None else ''} {str(resource).replace('_', ' ')}",
                                   foundation_resource)
                      if resource not in RESOURCE_IDS and resource != "cp" and foundation_resource else None)
        if named_cost and (named_cost[1] or amount):
            costs.append((named_cost[0]["resource_id"], int(named_cost[1] or amount)))
            note_variable(named_cost[0]["resource_id"], int(named_cost[1] or amount), part)
            # "1 CP and one Reagent Stock", "2 Stamina and 3 Marks": every part is paid (audit F6).
            # "2 Path resource" is CP: "CP means the character's current Path resource",
            # sys-resources-states 2026-09-29 -- Star-Sovereign Core State, Dream Mirror Domain, Iron Oath Boundary.
            for amount_text, pool_name in re.findall(rf"\b(\d+)\s+(CP|Path resources?|{'|'.join(path_keys.POOL_KEYS)})\b", part.get("text") or "", re.I):
                if pool_name.upper() == "CP" or pool_name.lower().startswith("path"):
                    pool, picked = _choose_pool(mechanic, action_id, primary, pools, powering)
                    choice = choice or picked
                else:
                    pool = path_keys.pool_key(pool_name)
                costs.append((RESOURCE_IDS[pool], int(amount_text)))
        elif resource in RESOURCE_IDS and amount is not None:
            costs.append((RESOURCE_IDS[resource], int(amount)))
            note_variable(RESOURCE_IDS[resource], int(amount), part)
        else:
            unpaid.append(str(part.get("text") or resource))
    return costs, choice, unpaid, variable


def _held_resources(pools: Any, foundation_resource: Any) -> set[str] | None:
    """The resources this character can pay with: its Path pools, Martial Focus (every character has it) and its named pools;
    None when the pools are not known (a caller that passes none), which leaves every resource payable as it always was."""
    if not pools:
        return None
    return ({RESOURCE_IDS[name] for name in pools if name in RESOURCE_IDS} | {RESOURCE_IDS["martial_focus"]}
            | {row["resource_id"] for row in _named_list(foundation_resource)})


def _way_words(costs: list[tuple[str, int]], foundation_resource: Any) -> str:
    """What a way to pay costs, in words: "15 Qi", "Martial Focus", "1 Devoured Essence"."""
    named = {row["resource_id"]: row["name"] for row in _named_list(foundation_resource)}
    focus = RESOURCE_IDS["martial_focus"]
    return " + ".join(("Martial Focus" if amount == 1 else f"{amount} Martial Focus") if resource == focus
                      else f"{amount} {named.get(resource) or resource_name(resource, amount)}"
                      for resource, amount in costs)


def _cost_ways(mechanic: dict[str, Any], primary: str, pb: int, action_id: str, diagnostics: list[str], pools: Any = (),
               powering: dict[str, str] | None = None, *,
               foundation_resource: dict[str, Any] | None = None
               ) -> tuple[list[tuple[int, list[tuple[str, int]], str]], str | None, list[dict[str, Any]]]:
    """Every way this character can pay the ability's printed cost, as (the printed alternative's number, its costs, them in
    words) in the order printed, the pool the player may pick for its generic CP, and the first way's variable cost parts.

    The user pays ONE printed alternative -- "Cost: 15 Stamina or 15 CP" is two ways, not the price of both -- and ``cost``
    is the authority's own shape for that: a list of alternatives, each a list of parts, "cp" being whichever Path pool pays
    this ability (``_choose_pool``).  Only the first was ever read, so an ability whose first way was a pool the character
    lacks (Great Sage Equal to Heaven's Stamina, for a Qi character) could not be used at all (hunt 3, 2026-09-28: forced,
    only END_TURN offered).  A way that needs a pool the character does not have, or a resource combat does not model, is not
    theirs to choose; two ways that land on the same cost for this character (a Body Path's "15 Stamina" and "15 CP") are one.
    A cost with one alternative, or none this character can pay, is read as before: its first."""
    alternatives = mechanic.get("cost") or []
    readings = [(number, *_one_way(mechanic, alternative, primary, pb, action_id, pools, powering, foundation_resource))
                for number, alternative in enumerate(alternatives)] or [(0, [], None, [], [])]
    held = _held_resources(pools, foundation_resource)
    payable = [reading for reading in readings if not reading[3] and (held is None or all(resource in held for resource, _ in reading[1]))] \
        if len(readings) > 1 else []
    if not payable:
        number, costs, choice, unpaid, variable = readings[0]
        diagnostics.extend(f"{mechanic['name']}: cost not automated ({text})" for text in unpaid)
        return [(number, costs, "")], choice, variable
    ways: list[tuple[int, list[tuple[str, int]], str]] = []
    seen: set[tuple[tuple[str, int], ...]] = set()
    for number, costs, _choice, _unpaid, _variable in payable:
        if tuple(sorted(costs)) not in seen:
            seen.add(tuple(sorted(costs)))
            ways.append((number, costs, _way_words(costs, foundation_resource)))
    # The pool the player picks for CP is offered even when two ways collapsed into one for the pool it now names: switching
    # it is what makes the other way a distinct one.
    return ways, next((reading[2] for reading in payable if reading[2]), None), list(payable[0][4])


def _costs_and_ways(mechanic: dict[str, Any], primary: str, pb: int, action_id: str, diagnostics: list[str], pools: Any = (),
                    powering: dict[str, str] | None = None, *, foundation_resource: dict[str, Any] | None = None
                    ) -> tuple[list[tuple[str, int]], list[ResourceDefinition], str | None, list[tuple[int, list[tuple[str, int]], str]], list[dict[str, Any]]]:
    """(the costs of the first way to pay, the resources its once-per-fight limit adds, the pool the player may pick for its CP,
    each other way to pay as (the printed alternative's number, its costs, in words), the first way's variable cost parts).
    A limit is one use however it is paid, so every way spends the same ``resource:uses.<ability>``."""
    ways, choice, variable = _cost_ways(mechanic, primary, pb, action_id, diagnostics, pools, powering, foundation_resource=foundation_resource)
    extra: list[ResourceDefinition] = []
    limit: list[tuple[str, int]] = []
    if _fight_limited(mechanic):  # owner ruling 2026-09-29: scene/day/week/rest limits are one use per fight
        own = mechanic.get("same_use")  # True: the ability this belongs to; a record id: that ability's use
        counter, cost = _uses_of(own if isinstance(own, str) else action_id.split("+")[0] if own else action_id,
                                 pb if re.match(r"(text:)?pb times per (scene|\w+ rest)", str(mechanic["use_limit"]).lower())
                                 else 2 if "twice" in mechanic["use_limit"] else 1)
        extra.append(counter)
        limit = [cost]
    return [*ways[0][1], *limit], extra, choice, [(number, [*costs, *limit], words) for number, costs, words in ways[1:]], variable


def _costs(mechanic: dict[str, Any], primary: str, pb: int, action_id: str, diagnostics: list[str],
           pools: Any = (), powering: dict[str, str] | None = None, *,
           foundation_resource: dict[str, Any] | None = None
           ) -> tuple[list[tuple[str, int]], list[ResourceDefinition], str | None, list[dict[str, Any]]]:
    """What using the ability costs, paid the first way this character can (see ``_cost_ways``), and its variable cost parts;
    a caller that can offer the other ways too (the actions, ``_add_ways``) asks ``_costs_and_ways``."""
    costs, extra, choice, _others, variable = _costs_and_ways(mechanic, primary, pb, action_id, diagnostics, pools, powering, foundation_resource=foundation_resource)
    return costs, extra, choice, variable


def _variable_spend_effects(effects: list[dict[str, Any]], variable: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Wrap ``effects`` in the one general spend effect for each variable cost part (combat/ext/pool_spend.py).

    The action's own cost already paid the printed minimum, so the effect spends only the rest, up to the printed cap
    (a number or a formula such as "pb"), chosen at use through the shared choice transport. Its nested effects run with
    the extra dice scaled per unit spent and with the total available as the formula variable ``pool_spent``.
    """
    for spec in reversed(variable or []):
        effects = [{"type": "spend_pool_scaled", "resource_id": spec["resource_id"],
                    "counted_cost": int(spec["minimum"]),
                    "maximum": spec.get("maximum"),
                    **({"maximum_formula": spec["maximum_formula"]} if spec.get("maximum_formula") else {}),
                    **({"per_unit": spec["per_unit"]} if spec.get("per_unit") else {}),
                    "effects": effects}]
    return effects


def _add_ways(built: dict[str, dict[str, Any]], key: str, ways: list[tuple[int, list[tuple[str, int]], str]]) -> list[str]:
    """A row of the ability for each other way to pay it ("Great Sage Equal to Heaven (15 Qi)"), added to ``built`` beside its
    row; the built keys made.  Each is the same ability -- same effects, target and limits, ``way_of`` naming the row it copies
    -- so the talents that change it (apply_modifiers) change every way alike, and the way is the printed alternative's number
    in its id.  The first way keeps the ability's own name and id."""
    row, made = built[key], []

    base_key = row["action_id"]
    base_label = row["name"]
    # Only an ability with another way to pay has a family: a row with no alternatives is one plain action,
    # and annotating it would make every compiled action (and every plug-in clone of one) a variant family.
    # action_variants.settle_families gives a base its identity back when a modifier, augment or plug-in adds a choice.
    row["variant"] = variant(base_key, base_label) if ways else None
    way_once = (row["mechanic"].get("way_once") or {})
    for number, costs, words in ways:
        way_key = f"{key}#pay{number}"
        typed_copy = copy.deepcopy(row["typed"])
        if once := way_once.get(number):
            typed_copy["one_a_turn"] = once
        built[way_key] = {**row, "action_id": f"{row['action_id']}#pay{number}", "name": f"{row['name']} ({words})", "costs": list(costs),
                          "typed": typed_copy, "modifiers": [], "way_of": key,
                          "variant": variant(base_key, base_label, [choice("payment", str(number), words,
                                                                             cost_delta(costs, row["costs"]))])}
        made.append(way_key)
    return made


def _resolve_required_resource(name: str, *, primary: str, pools: Any, foundation_resource: dict[str, Any] | None) -> str | None:
    """The real resource id a "while you have X"/"already have X" trigger name resolves to for this
    character: its own Foundation resource, a Path pool it actually has, or Martial Focus. None when the character does not hold anything by that name (a
    stance/mode word like "Body Lightening", or another Foundation's resource)."""
    for row in _named_list(foundation_resource):
        if name.lower().rstrip("s") == row["name"].lower().rstrip("s"):
            return row["resource_id"]
    if name.lower() == "martial focus":
        return RESOURCE_IDS["martial_focus"]
    for pool_name in pools:
        if name.lower() == pool_name.lower():
            return RESOURCE_IDS[pool_name]
    return None


def _reaction_range_ft(mechanic_id: str, mechanic: dict[str, Any], trigger_range: int | None, cl: int) -> int | None:
    """A trigger's explicit distance wins; otherwise use the ability's Range.

    Generic reactions must not turn a printed numeric Range into unlimited
    reach just because the trigger says 'within range' or omits the number.
    Reviewed level bands override the header; printed realm range increases
    supply the same contract when the authority has only the base distance.
    Non-distance headers (Self, special, etc.) retain the trigger contract.
    """
    if trigger_range is not None:
        return trigger_range
    reach = mechanic.get("range") or {}
    scaled = next((int(feet) for low, high, feet in reach.get("feet_by_cl") or [] if low <= cl <= high), None)
    if scaled is not None:
        return scaled
    return reach.get("feet") if reach.get("kind") in {"feet", "touch", "reach"} else None


def _reaction_range_reference(kind: str, requires_mark: str | None, mark_on: str | None) -> str:
    """Creature measured by a printed Range when the trigger omits a distance.

    Attack/damage responses aimed at the triggering attacker measure the
    source. Ally responses protect the event's subject, except when the
    trigger names a marked source (not a marked subject). Movement,
    condition and creature-action events measure their triggering subject.
    Explicit trigger distances keep their existing hook contract.
    Shared with the runtime fallback for sealed legacy null-range rows.
    """
    if kind in {"attacked", "hit", "missed", "damaged", "critical_hit", "natural_1"}:
        return "source"
    if kind in {"ally_attacked", "ally_hit", "ally_missed", "ally_damaged"} and requires_mark and mark_on != "subject":
        return "source"
    return "subject"


# Trigger kinds that answer one attack before its hit or miss is final: only there can an
# ac_bonus typed duration="triggering_attack" count.
_TRIGGERING_ATTACK_KINDS = {"attacked", "ally_attacked", "hit", "ally_hit"}


def _effects_need_triggering_attack(effects: Any) -> bool:
    """Whether an effect tree carries an attack-only AC bonus (``duration="triggering_attack"``).

    Read from the typed effects themselves, never from an ability id: any option or row whose
    effects include such an ``ac_bonus`` needs a triggering attack to run.
    """
    return any(isinstance(effect, dict) and effect.get("type") == "ac_bonus"
               and effect.get("duration") == "triggering_attack"
               for effect in _walk(effects or []))


def _has_a_price(row: dict[str, Any]) -> bool:
    """Whether taking this free response uses something up: a resource, or a mark it spends."""
    return bool(row.get("costs")) or any(effect.get("type") == "spend_mark" for effect in row.get("effects") or [])


def _states(*groups: Any) -> list[str]:
    """One list of states out of several, each a name or a list of them."""
    return [state for group in groups for state in ([group] if isinstance(group, str) else group)]


def _generic_reaction(mechanic_id: str, mechanic: dict[str, Any], *, pb: int, numbers: dict[str, int], primary: str,
                      pools: Any, diagnostics: list[str],
                      powering: dict[str, str] | None = None,
                      foundation_resource: dict[str, Any] | None = None,
                      free: bool = False) -> tuple[list[dict[str, Any]], list[ResourceDefinition], tuple[str, str, str] | None] | None:
    """A reaction row the sealed engine's generic hooks can run (combat/typed_reactions.py), or None
    when its trigger is not one of the supported kinds (owner 2026-09-25: reactions must fire), or
    (owner 2026-09-26) names a "while you have X" resource this character does not actually hold --
    reported via ``diagnostics`` rather than compiled unrestricted.
    ``free`` (owner 2026-09-26) marks a Foundation resource-generation trigger (e.g. Generate Mirror
    Trace): a no_action printed effect, not a Reaction, so it never costs or requires one.
    ``costless_when`` passes event limits such as {"repeats": "phrase"} to technique reactions.
    A split "Choose one" menu runs _default_reaction_option's pick for the trigger; a player who is asked sees every option.
    One row per trigger the reaction answers (owner 2026-09-26, "i want all the reactions usable": a reading in
    activation.trigger_events can name several, e.g. "knocked Prone or moved against your will");
    they share the feature id, so the reaction plan, costs and once-limits treat them as the one reaction."""
    from .reaction_triggers import classify_mechanic_all, trigger_qualifiers

    trigger = (mechanic.get("activation") or {}).get("trigger")
    # The same reading the reaction report counts (reaction_triggers.distribution): the normalized-trigger rewrites
    # and "you or an ally" included. The compiler read the phrase classifier alone, so 10 reactions the rewrites
    # make runnable were never compiled and 8 "you or an ally" ones covered only you (Astra's audit, 2026-09-26).
    matches = [match for match in classify_mechanic_all(mechanic) if match.runnable]
    if not matches:
        return None
    match = matches[0]
    qualifiers = (mechanic.get("activation") or {}).get("trigger_qualifiers")
    if qualifiers is None:
        qualifiers = trigger_qualifiers(trigger, mechanic.get("use_limit"))
    # Auto keeps its preset/default. Retain every resolved mode for manual
    # consent: eligibility must inspect the chosen effect tree, not the preset.
    # The preset is per trigger row below: an option needing the triggering attack
    # is neither the preset nor a retained mode on a non-attack trigger row.
    options = [option for option in mechanic.get("options") or [] if isinstance(option, dict)]
    option_index = None
    if len(options) >= 2:
        option_index = _default_reaction_option(options, match.kind)
        base_effects = list(options[option_index].get("effects") or [])
    else:
        base_effects = [*(mechanic.get("effects") or []), *(effect for option in options for effect in option.get("effects") or [])]
    if not base_effects:
        return None
    requires_resource = None
    # A reviewed classification that types requires_resource explicitly null has already
    # judged the printed resource name unresolvable for this row (e.g. a stance word naming
    # no pool); the sentence-derived qualifiers must not reintroduce the gate and drop it.
    # An explicit name typed in classification is not honoured here when the sentence
    # names nothing (match.requires_resource or qualifiers below wins); no row types a
    # name there today, so that asymmetry is inert.
    typed_classification = (mechanic.get("activation") or {}).get("classification") or {}
    needed = None if typed_classification.get("requires_resource", "unset") is None else (
        match.requires_resource or qualifiers.get("requires_resource"))
    if needed:
        requires_resource = _resolve_required_resource(needed, primary=primary, pools=pools, foundation_resource=foundation_resource)
        if requires_resource is None:
            diagnostics.append(f"{mechanic['name']}: reaction requires \"{needed}\", not a resource this character holds")
            return None
    action_id = f"reaction:typed.{mechanic_id}"
    costs, extra, choice, ways, variable = _costs_and_ways(mechanic, primary, pb, action_id, diagnostics, pools, powering, foundation_resource=foundation_resource)
    choice_entry = (action_id, mechanic["name"], choice) if choice else None
    def resolve_effects(raw):
        resolved = _variable_spend_effects(name_damage_effects(raw, mechanic["name"]), variable)
        # Reviewed distance scaling applies equally to preset and manual modes.
        for effect in _walk(resolved):
            for low, high, feet in effect.get("distance_ft_by_cl") or []:
                if low <= int(numbers.get("cl") or 1) <= high:
                    effect["distance_ft"] = feet
                    break
        return resolved

    # One preset per trigger row, chosen from the options that trigger can actually run: an
    # option whose effects need the triggering attack (an ac_bonus with duration
    # "triggering_attack") is not offered or auto-picked on a non-attack trigger such as
    # Initiative, where no attack spec exists for block_ac_bonus to grant against. The
    # shared preset above is only the starting pick; a trigger that cannot run it falls
    # back to _default_reaction_option among its eligible options.
    prepared: list[tuple[Any, list[dict[str, Any]], int | None, list[int] | None]] = []
    for trigger_match in matches:
        if len(options) >= 2:
            eligible = [index for index, option in enumerate(options)
                        if trigger_match.kind in (option.get("answers") or [trigger_match.kind])  # "redirect a miss, or catch a hit"
                        and (trigger_match.kind in _TRIGGERING_ATTACK_KINDS
                             or not _effects_need_triggering_attack(option.get("effects") or []))]
            if not eligible:
                continue
            preset = option_index if option_index in eligible else eligible[
                _default_reaction_option([options[index] for index in eligible], trigger_match.kind)]
            prepared.append((trigger_match, resolve_effects(list(options[preset].get("effects") or [])), preset, eligible))
        else:
            raw_effects = list(base_effects)
            if trigger_match.kind not in _TRIGGERING_ATTACK_KINDS:
                raw_effects = [effect for effect in raw_effects
                               if not (isinstance(effect, dict) and effect.get("type") == "ac_bonus"
                                       and effect.get("duration") == "triggering_attack")]
            if not raw_effects or (trigger_match.kind not in _TRIGGERING_ATTACK_KINDS
                                   and _effects_need_triggering_attack(raw_effects)):
                continue
            prepared.append((trigger_match, resolve_effects(raw_effects), None, None))
    if not prepared:
        return None
    # Changed by a form (while_active): the changed one answers in that state, the usual one outside it.
    activation = mechanic.get("activation") or {}
    asked = [mechanic.get("requires_state") or activation.get("requires_state") or [], activation.get("needs") or []]  # as a button's "needs"
    in_state = {**{limit: value for limit, key in (("while", "state"), ("unless", "unless_state")) if (value := mechanic.get(key) or activation.get(key))},
                **({"self": _states(*asked)} if any(asked) else {})}

    def where_of(match):  # the reading's own "self" holds as well
        own = match.where or {}
        return {**own, **in_state, **({"self": _states(own["self"], in_state["self"])} if "self" in own and "self" in in_state else {})}

    # A reviewed row may type a qualifier its printed trigger does not spell out
    # (or spells in words the classifier can miss): activation.requires_sight /
    # requires_shield. typed_reactions reads both before it offers the reaction.
    rows = [{
        "feature_id": mechanic_id, "block": "generic", "name": mechanic["name"], "kind": match.kind,
        **{flag: activation[flag] for flag in ("family", "announcement") if activation.get(flag)},
        **({"stands_for": mechanic["stands_for"]} if mechanic.get("stands_for") else {}),
        **({"pay_effects": payment} if (payment := activation.get("pay_on", {}).get(match.kind)) else {}),
        **({"range_scale": mechanic["range_scale"]} if mechanic.get("range_scale") else {}),
        **({"subject_relation": mechanic["subject_relation"]} if mechanic.get("subject_relation") else {}),
        **({"allow_self_source": True} if mechanic.get("allow_self_source") is True else {}),
        "melee_only": match.melee_only, "ranged_only": match.ranged_only,
        "range_ft": reaction_reach(mechanic, match.kind, _reaction_range_ft(mechanic_id, mechanic, match.range_ft, int(numbers.get("cl") or 1))),
        "natural_reach": match.natural_reach,
        **({"melee_reach": True} if match.melee_reach else {}), **({"crosses": match.crosses} if match.crosses else {}),
        **({"requires_sight": True} if match.requires_sight or activation.get("requires_sight") is True else {}),
        **({"requires_sight_of_subject": True} if activation.get("requires_sight_of_subject") else {}),  # "an ally you can see"
        **({"requires_shield": True} if activation.get("requires_shield") is True else {}),
        # "Moves at least 30 feet" (step 8, owner 2026-09-26): typed_reactions.on_creature_event checks the move's length.
        "min_move_ft": match.min_move_ft or int(qualifiers.get("min_move_ft") or 0),
        **({"movement_measure": "turn"} if match.kind == "moved" and qualifiers.get("movement_measure") == "turn" else {}),
        # "You or an ally ..." also covers the reactor itself (owner 2026-09-26 review).
        "includes_self": match.includes_self if match.includes_self is not None
        else bool(qualifiers.get("includes_self")),
        # A reading's limits (combat/reaction_triggers.py TriggerMatch, owner 2026-09-26).
        "any_subject": match.any_subject, "allies_only": match.allies_only, "self_only": match.self_only, "mark_on": match.mark_on,
        **({"at_step": True} if match.at_step else {}), "opportunity_only": match.opportunity_only, "source_within_reach": match.source_within_reach,
        "requires_hearing_technique": match.requires_hearing_technique, "rolls": sorted(match.rolls), "outcome": match.outcome,
        "toward": match.toward, "reading": match.reading, "economies": sorted(match.economies), "natural": sorted(match.natural),
        **({"where": where} if (where := where_of(match)) else {}),
        "action": match.action, "source_name": match.source_name, "min_cost": match.min_cost, "grappling": match.grappling,
        "costs": [{"resource_id": resource, "amount": amount} for resource, amount in costs],
        **{word: mechanic[word] for word in ("cost_credit", "per_arrival", "per_rescued_ally", "around_ft") if mechanic.get(word)},
        **({"or_costs": [[{"resource_id": resource, "amount": amount} for resource, amount in way] for _number, way, _words in ways],
            **({"or_cost_once": [mechanic["way_once"].get(number) for number, _way, _words in ways]}
               if mechanic.get("way_once") else {})} if ways else {}),
        # Owner 2026-09-26: limits combat can now check (combat/reaction_triggers.py); empty/None means
        # the trigger named none on that axis, so the row is unrestricted there (unchanged behavior).
        # Runtime damage filters compare against uppercase engine damage identifiers.
        **({"stock": mechanic["stock"]} if "stock" in mechanic else {}),
        "save_abilities": sorted(match.save_abilities), "damage_types": sorted(kind.upper() for kind in match.damage_types),
        "conditions": sorted(match.conditions), "requires_resource": requires_resource,
        # A "bearing your <Mark>"/"a marked creature" subject (owner 2026-09-26): the printed name, or
        # "*" for any mark -- combat/typed_reactions.py resolves it against the reactor's own placed
        # marks at runtime, no per-character resolution needed here.
        # Reviewed trigger readings own their eligibility. A mark mentioned
        # in another printed alternative must not constrain every recipient.
        "requires_mark": match.requires_mark,
        **({"costless_when": mechanic["costless_when"]} if mechanic.get("costless_when") else {}),
        **{key: mechanic[key] for key in ("guard_party", "share_defense", "shield_stamp", "while_incapacitated") if mechanic.get(key)},
        **({"lent_to": mechanic["lent_to"]} if mechanic.get("lent_to") and not (isinstance(mechanic["lent_to"], dict) and mechanic.get("form_of")) else {}),
        **({"requires_zone_los": zone_name} if (zone_name := match.requires_zone_los or qualifiers.get("requires_zone_los")) else {}),
        # "targets your bonded spirit, ...": an ally_* row naming its protected subject as the
        # reactor's own summon(s); combat/typed_reactions._ally_row_ok enforces it. Inert when empty.
        **({"subject_summon_groups": sorted(match.subject_summon_groups)} if match.subject_summon_groups else {}),
        # Trigger timing does not override action economy: named follow-ups can
        # themselves cost a Reaction. Only explicitly free activations ride it.
        **{key: mechanic[key] for key in ("move", "brace", "share_hp", "seated") if mechanic.get(key)},
        "effects": row_effects, "numbers": numbers, "use_limit": mechanic.get("use_limit"), "free": free,
        # A printed once-per limit (owner 2026-09-26): a free generator has no Reaction to cap it; responses that share
        # one ("spend a Waning Mark once per round") share its group.
        "once": mechanic.get("once") or qualifiers.get("once"),
        "once_group": mechanic.get("once_group"), **({"one_a_turn": True} if mechanic.get("one_a_turn") else {}), "requires_self_mark": mechanic.get("requires_self_mark"),
        # "After the triggering act resolves" (Yang's Overheat Force): run once the attack is over (audit F10).
        "after": mechanic.get("after"),
        **({"before_resistance": True} if mechanic.get("before_resistance") else {}),
        **({"instead_of": mechanic["instead_of"]} if mechanic.get("instead_of") else {}),
        # Optional recipient selection for a granted condition-reaction attack.
        # Absent metadata preserves source-bound reactions in saved bundles.
        **({"reaction_target": mechanic["reaction_target"]} if mechanic.get("reaction_target") else {}),
        # Optional printed CP-spend threshold; inert for rows without it.
        **({"min_cp_cost": int(mechanic["min_cp_cost"])} if mechanic.get("min_cp_cost") else {}),
        # A printed "Prerequisite: CL N+" gate, enforced at admission by activation_requirements.
        **({"min_cl": int(mechanic["min_cl"])} if mechanic.get("min_cl") else {}),
        # Deafened (2024, owner 2026-09-26): its targets must hear the reactor, or the reactor must hear the trigger.
        "requires_hearing": bool(mechanic.get("requires_hearing")),
        "reactor_hears": bool(qualifiers.get("reactor_hears")),
        # The menu and the option this row runs on Auto (step 14).
        **({"option_labels": [str(option.get("label") or f"Option {index + 1}") for index, option in enumerate(options)],
            "option": row_option_index} if row_option_index is not None else {}),
    } for match, row_effects, row_option_index, _eligible in prepared]
    for row, (match, *_prepared) in zip(rows, prepared):
        if match.range_ft is None and row["range_ft"] is not None:
            row["range_reference"] = _reaction_range_reference(match.kind, match.requires_mark, match.mark_on)
    for row in rows[1:]:  # each row its own copy: modifiers and runtime state attach per row
        row["effects"] = copy.deepcopy(row["effects"])
    if option_index is not None:
        # Each row retains only the modes its own trigger can run (see prepared above);
        # mode indices stay the printed option indices, so a reaction-plan pick still
        # names the same option on the rows where that option is eligible.
        for row, (_trigger_match, _row_effects, _row_option, eligible) in zip(rows, prepared):
            modes = []
            for index in eligible or []:
                option = options[index]
                modes.append({"index": index, "label": row["option_labels"][index],
                              "effects": resolve_effects(option.get("effects") or [])})
            row["reaction_modes"] = modes
    return rows, extra, choice_entry


# What an option is worth to the AI's default pick, by effect type; the trigger's own answer counts extra
# (an AC bonus against an attack roll, a reduction against damage).
_OPTION_VALUE = {"damage": 5, "extra_damage": 5, "condition": 4, "temp_hp": 4, "healing": 4, "ac_bonus": 3, "attack_modifier": 3,
                 "advantage": 3, "disadvantage": 3, "resistance": 3, "immunity": 3, "damage_modifier": 3, "half_damage": 3,
                 "forced_movement": 2, "gain_resource": 2, "mark": 1, "movement": 1, "speed": 1}
_OPTION_ANSWERS = {"attacked": {"ac_bonus", "attack_modifier", "disadvantage"},
                   "hit": {"ac_bonus", "attack_modifier", "damage_modifier", "resistance", "immunity", "half_damage", "temp_hp"},
                   "damaged": {"damage_modifier", "resistance", "immunity", "half_damage", "temp_hp"},
                   # A push or pull about to land is answered by cutting it short (Anchor the Link's "reduce forced movement by 10 feet";
                   # rider lane C13): typed_reactions.on_forced_movement reduces the distance by a forced_movement row.
                   "forced_moved": {"forced_movement"}}

_HELPS_OTHERS = re.compile(r"\b(?:servant|summon|companion|construct|minion)s?\b", re.I)


def _default_reaction_option(options: list[dict[str, Any]], kind: str) -> int:
    """The option a reaction runs until the player picks one (step 14): the most valuable by effect type,
    the first printed on a tie."""
    answers = _OPTION_ANSWERS.get(kind.removeprefix("ally_"), set())

    def worth(effect: dict[str, Any]) -> int:
        # Help for a servant or an ally may have nobody to land on (Harvest the Fallen's "one Death servant
        # you control regains HP" for a character without one).
        if effect.get("applies_to") == "ally" or _HELPS_OTHERS.search(str(effect.get("evidence") or "")):
            return 1
        return _OPTION_VALUE.get(effect.get("type"), 0) + (4 if effect.get("type") in answers else 0)

    def value(option: dict[str, Any]) -> int:
        effects = option.get("effects") or []
        if any(effect.get("type") == "on_summon" for effect in effects):
            return 1  # the character may have no servant to receive it
        return sum(worth(effect) for effect in _walk(effects))

    return max(range(len(options)), key=lambda index: (value(options[index]), -index))


def primary_resource(owner_sheet: dict[str, Any]) -> tuple[str, int, str]:
    """(resource id, maximum, label) of the character's Path resource (CP)."""
    resource = _json(owner_sheet["ability_scores_and_statistics"].get("primary_resource")) or {}
    name = str(resource.get("name") or "Qi")
    return RESOURCE_IDS.get(path_keys.pool_key(name), RESOURCE_IDS["qi"]), int(resource.get("maximum") or 0), name


@dataclass(frozen=True)
class FightEquipment:
    """The fighter's carried kit and the physical weapons another fighter can take."""

    actor_key: str
    kit: dict[str, Any]
    owner_items: list[dict[str, Any]]
    attunement: dict[str, Any]
    weapons: list[dict[str, Any]]
    metal_weight: int = 1


def short_key(actor_id: str) -> str:
    """The fighter's own part of every action id."""
    return hashlib.sha256(actor_id.encode("utf-8")).hexdigest()[:10]


def prepare_fight_equipment(owner_sheet: dict[str, Any], *, actor_id: str,
                            owner_items: list[dict[str, Any]] | None = None,
                            left_behind: list[str] | None = None,
                            attuned: list[str] | None = None) -> FightEquipment:
    """Resolve inventory choices before compiling attacks with each wielder's own training."""
    kit = next((row.get("starting_kit") for row in owner_sheet.get("equipment") or [] if isinstance(row, dict) and row.get("starting_kit")), {}) or {}
    kit = _combat_equipment(kit)
    # What the owner leaves behind for this fight (owner 2026-09-27, the sheet's Items tab).
    kit, owner_items = _leave_behind(kit, list(owner_items or []), left_behind)
    from .fight_rules import ROWS, selection
    rules = [ROWS[key] for key in selection.get()]
    if any(row.get("rule", {}).get("no_attacks") == "weapon" for row in rules):
        kit = {**kit, "items": [item for item in kit.get("items", ()) if not item.get("item_id", "").startswith("tianxia.mortal.weapon.")]}
        kit.pop("resolved_treasure_weapon", None)
        owner_items = [item for item in owner_items if item.get("kind") != "weapon"]
    # Attunement (owner 2026-09-28): an unattuned treasure fights as its base item.
    attuning = attunement(kit, owner_items, attuned, sheet=owner_sheet)
    if not attuning["live"]:
        kit, owner_items = _unattuned(kit, owner_items, set(attuning["attuned"]), set(attuning["attunable"]))
    # Items the owner gave (factory_authoring/owner_items.py): given weapons fight
    # beside the kit's, and an equipped given armour replaces the kit armour.
    from factory_authoring.owner_items import equipped_armour

    given_armour = equipped_armour(owner_items or [])
    if given_armour:
        kit = {**kit, "resolved_treasure_armor": given_armour}
    actor_key = short_key(actor_id)
    # A key survives an earlier belonging being left behind (combat/treasure_equipment.py).
    given = [{**row["record"], "inventory_key": given_item_key(index, row)}
             for index, row in enumerate(owner_items) if row.get("kind") == "weapon"]
    named, kit = named_arms(kit, owner_items, attuning["attuned"])
    given += named
    weapons = []
    for row in _weapon_rows(kit, given):
        suffix = row["item_id"].split(".")[-1] + ("." + row["key"] if row["key"] else "")
        weapons.append({"owner_action": f"action:typed.{actor_key}.weapon.{suffix}", "row": row})
    return FightEquipment(actor_key, kit, owner_items, attuning, weapons, next((row["metal_weight"] for row in rules if "metal_weight" in row), 1))


_COMPILED: OrderedDict[bytes, bytes] = OrderedDict()


def compile_character(owner_sheet: dict[str, Any], *, typed_authority: dict[str, Any] | None = None,
                      **choices: Any) -> dict[str, Any]:
    """``_compile_character``, worked out once for the same sheet and choices. Every caller gets its own copy."""
    if typed_authority:
        return _compile_character(owner_sheet, typed_authority=typed_authority, **choices)
    key = hashlib.sha256(json.dumps([rule_sha256(TYPED_AUTHORITY), owner_sheet, choices], default=vars).encode()).digest()
    if key not in _COMPILED:
        _COMPILED[key] = pickle.dumps(_compile_character(owner_sheet, **choices), pickle.HIGHEST_PROTOCOL)
        while len(_COMPILED) > 64:
            _COMPILED.popitem(last=False)
    _COMPILED.move_to_end(key)
    return pickle.loads(_COMPILED[key])


def _compile_character(owner_sheet: dict[str, Any], *, actor_id: str, typed_authority: dict[str, Any] | None = None,
                      owner_items: list[dict[str, Any]] | None = None, powering: dict[str, str] | None = None,
                      reaction_plan: dict[str, Any] | None = None,
                      held_weapons: list[dict[str, Any]] | None = None,
                      summon_plan: dict[str, Any] | None = None, left_behind: list[str] | None = None,
                      attuned: list[str] | None = None, equipment: FightEquipment | None = None, only_owned: bool = False) -> dict[str, Any]:
    """``equipment``: this fighter's already resolved kit when compiling a whole roster.
    ``only_owned``: no more than what the character has, by id, and the numbers it uses them with: what Forged Techniques and Immortal Arts are made from.
    ``summon_plan``: the owner's pick of this character's creatures (combat/summons.py: {group: count, "beasts": [...]}).
    ``held_weapons``: the other fighters' weapons in the same fight ({"owner_action", "row"} from their bundles'
    "weapons"), compiled with this character's own numbers and offered only while it holds one it took."""
    from . import lifetime
    owner_sheet = lifetime.project(owner_sheet, equipment.owner_items if equipment else owner_items or [])
    if (div := owner_sheet.get("divinity")) and not owner_sheet.get("divinity_applied"):
        from .divinity import project
        owner_sheet = project(owner_sheet, div)
    authority = typed_authority or rule_json(TYPED_AUTHORITY)
    if "gu" in owner_sheet and "creature" not in owner_sheet:
        from .living_sources import active_sheet
        owner_sheet = active_sheet(owner_sheet, authority["mechanics"])
    typed_resources = authority.get("resources") or {}
    identity = owner_sheet.get("identity") or {}
    pb = published_total(identity.get("proficiency_bonus"), default=2)
    if equipment is None:
        equipment = prepare_fight_equipment(owner_sheet, actor_id=actor_id, owner_items=owner_items,
                                            left_behind=left_behind, attuned=attuned)
    kit, owner_items, attuning = equipment.kit, equipment.owner_items, equipment.attunement
    # Worn ability-enhancing treasures change the combat scores only (see
    # combat/treasure_equipment.py); the build sheet underneath is untouched.
    base_sheet = owner_sheet
    owner_sheet = project_ability_equipment(base_sheet, wondrous_equipment(kit, owner_items), attuning["worn"])
    enhanced = owner_sheet is not base_sheet
    stats = owner_sheet["ability_scores_and_statistics"]
    mods, scores = ability_modifiers(owner_sheet), base_scores(owner_sheet)
    diagnostics: list[str] = []
    # Only stabilized scores may change CP or satisfy prerequisites. There is
    # no continuous worn-and-attuned time record, so these read the base sheet.
    resource = _json(base_sheet["ability_scores_and_statistics"].get("primary_resource")) or {}
    primary_name = path_keys.pool_key(str(resource.get("name") or "Qi"))
    primary = primary_name if primary_name in RESOURCE_IDS else "qi"
    # Each Path keeps its own CP pool (a Body + Spirit character has Stamina and Resonance;
    # smoke test 2026-09-25: only the primary pool was built, so Stamina actions were unusable).
    pools = {primary: int(resource.get("maximum") or 0)}
    for definition in resource.get("definitions") or []:
        name = path_keys.pool_key(str((definition or {}).get("name") or ""))
        if name in RESOURCE_IDS and name not in pools and (definition.get("max") is not None or definition.get("maximum") is not None):
            pools[name] = int(definition.get("max") if definition.get("max") is not None else definition.get("maximum") or 0)
    # What only this fighter has: a creature its whole body (combat/creatures.py sheet), a person the powers of the Core it carries.
    core = (owner_sheet.get("being") or {}).get("core")
    own = owner_sheet
    if core:
        die = max(row["hit_die"] for row in path_keys.PATHS.values() if row["pool"] in pools)
        own = core_abilities(core, int(identity["cultivation_level"]), pb, scores, die)
    creature = own.get("own_abilities") or {}
    from .spiritual_bodies import abilities
    being = owner_sheet.get("being") or {}
    body_powers = abilities(being, int(identity["cultivation_level"]), _require_maximum_hp(stats),
                            gu_cl=identity.get("path_levels", {}).get(path_keys.BY_SHORT_NAME["Gu"], identity["cultivation_level"]),
                            pb=pb) if being.get("spiritual_body") else {}
    body_powers.update(lifetime.powers(owner_sheet, owner_items))
    for power in body_powers.values():
        if traits := power.get("physiology"):
            identity = {**identity, "physiology": {**identity.get("physiology", {}), **traits}}
    mechanics = {**authority["mechanics"], **creature, **body_powers}
    for source in _insight_record_ids(owner_sheet):
        for pool, units in mechanics.get(source, {}).get("pool_bonus", {}).items():
            pools[pool] = pools.get(pool, 0) + units * pb
    for occurrence in (owner_sheet.get("aspects_and_talents") or {}).get("cultivation_insight_occurrences") or []:
        source = occurrence.get("insight_id") or occurrence.get("record_id")
        if units := mechanics.get(source, {}).get("chosen_pool_bonus"):
            from .table_growth import insight_choice

            choice = path_keys.pool_key(occurrence.get("parameters", {}).get("resource_pool", ""))
            picked = insight_choice(source, set(pools), choice)
            if picked["needs_choice"]:
                diagnostics.extend(picked["reasons"])
            else:
                pools[picked["parameters"]["resource_pool"]] += units * pb
    foundation_resource = _foundation_resource(owner_sheet)
    if foundation_resource or owner_sheet.get("second_foundation"):
        from non_aspect_authority.foundation_features import owned_features
        for feature in owned_features(owner_sheet):
            pool = mechanics.get(feature["id"], {}).get("pool_bonus")
            if pool in pools:
                pools[pool] += pb
    if "gu" in owner_sheet and "creature" not in owner_sheet:
        from .living_sources import INDEX, PATH
        level = identity["path_levels"][PATH] if "path_levels" in identity else identity["cultivation_level"]
        depth = owner_sheet["path_and_subpath"].get("depth", "Middling")
        bonus = next(units for _, _, name, units in INDEX["depths"] if name == depth)
        from .inner_land import opened, honey
        from .mythic import realm
        pools["nectar"] = max(level, pools["nectar"] + pb * bonus) + 2 * realm(level)
        if land := opened(owner_sheet):
            pools["honey"] = honey(land, pb)
    resources = [
        ResourceDefinition(resource_id=RESOURCE_IDS[name], initial=maximum, maximum=maximum) for name, maximum in pools.items()
    ] + [
        ResourceDefinition(resource_id=RESOURCE_IDS["martial_focus"], initial=1, maximum=1),
    ] + ([foundation_resource["definition"]] if foundation_resource else [])
    numbers = _typed_numbers(owner_sheet, mods, pb)
    # Use the same published basis as the score projection. The armour resolver
    # accounts for standing bonuses and the AC used to choose worn armour.
    base_ac, _ = armor_class_basis(stats.get("armor_class"))
    always_on_ac, armor_choice_ac = armour.sheet_ac_bonuses(owner_sheet, kit, mods, [])
    short = equipment.actor_key
    actions: list[ActionDefinition] = []
    # Abilities whose generic CP cost the player may assign to a Path pool (owner 2026-09-25, Q19);
    # populated wherever ``_choose_pool`` actually had a choice to make.
    choosable: list[tuple[str, str, str]] = []

    # Talents, acquired Insights, automatic Aspect base abilities and Path features.
    block = owner_sheet.get("aspects_and_talents") or {}
    # Repeated acquisitions retain their choices on the sheet, but each owned
    # talent supplies its combat definition only once.
    ids = list(dict.fromkeys(block.get("learned_talent_record_ids") or []))
    ids += _selected_insight_ids(block)
    if block.get("background_talent_record_id"):
        ids.append(block["background_talent_record_id"])
    from character_creation.feature_choices import contracts, picked, picked_components

    ids += picked_components(block)
    paths = owner_sheet.get("path_and_subpath") or {}
    ids += list(paths.get("path_feature_record_ids") or [])
    # Native acquisition exports parent-bound Subpaths as well as earned rows.
    # Resolve their source progressions once, before ordinary typed compilation.
    from .subpath_acquisition import acquired_features
    subpath_levels = acquired_features(owner_sheet, Path(__file__).resolve().parents[1])
    subpath_grants = {key: row['cl'] for key, row in subpath_levels.items() if row['cl'] >= row['min_cl']}
    # What a Path or Subpath gives goes by the level of that Path; general character values such as PB remain based on the character.
    from .table_levelup import features_of_lower_paths
    by_path = {**subpath_grants, **features_of_lower_paths(owner_sheet)}
    by_path |= {part: level for key, level in by_path.items() for part in (mechanics.get(key) or {}).get("split_into", ())}
    subpath_numbers = {**{key: {**numbers, 'cl': level} for key, level in by_path.items()}, **{key: {**numbers, **own["own_numbers"][key]} for key in creature}}
    ids += [*subpath_grants, *creature, *body_powers]
    ids += list(paths.get("source_granted_subpath_feature_record_ids") or [])
    ids += [row.get("feature_id") for row in paths.get("earned_feature_occurrences") or [] if isinstance(row, dict) and row.get("feature_id")]
    ids = [key for key in ids if key not in subpath_levels or key in subpath_grants]
    ids += _foundation_feature_ids(owner_sheet)
    ids += [row["id"] for row in method_mechanics.owned_features(owner_sheet)]
    ids += _origin_insight_ids(owner_sheet)
    # A Cultivation Insight the character chose at CL4/CL8/CL12/CL16/CL19 is a
    # record the character owns, so an Insight with a typed combat effect fights
    # exactly like any other owned record.  Insights with no typed effect are not
    # listed here: the sheet's Insights tab already shows every Insight the
    # character took (its printed benefit may be a passive, and its printed
    # +1 ability is already in the ability scores), and the fight's
    # "not automated yet" lists name abilities, not internal ids.
    ids += [key for key in _insight_record_ids(owner_sheet) if key in mechanics]
    ids = [background_alias(key, mechanics) for key in ids]
    insight_boundaries: dict[str, dict[str, Any]] = {}
    ids = _admit_insight_ids(ids, mechanics, diagnostics, insight_boundaries)
    admitted_insights = {key for key in ids if key.startswith("insight.")}
    # A record printing several abilities under one heading compiles as those abilities (owner 2026-09-26, Yin's
    # "Marking a Creature"; tools/build_typed_mechanics_authority.py apply_splits).
    # Of a Path feature that has the player choose one form, only the chosen form.
    forms = {key: row["parts_of"] for key, row in contracts().items() if row.get("parts_of")}
    treasures, wondrous = owned_treasures(kit, owner_items, attuning)
    for item in owner_items:
        record = item.get("record") or {}
        if "action" in record.get("lifetime", {}):
            key = record["consumable_id"]
            if key in body_powers:
                treasures[key] = 1
            else:
                treasures.pop(key, None)
    # Mundane gear with a use in a fight is spent like a consumable; a kit with its own printed uses counts those.
    for row in kit.get("items") or []:
        if str(row.get("item_id")).startswith("tianxia.mortal.gear.") and row["item_id"] in mechanics:
            treasures[row["item_id"]] = None if mechanics[row["item_id"]].get("charges") else int(row.get("quantity") or 1)
    ids += [key for key in treasures if key in mechanics]
    from .typed_reactions import rules as block_rules

    powers = [(part, key) for item, key in wondrous for part in (mechanics.get(item) or {}).get("split_into", [item])]
    parts, mechanics = bound([*item_parts(equipment.weapons, kit, owner_items), *powers], mechanics, block_rules().get("features") or {})
    ids += parts
    treasures.update(dict.fromkeys(parts))  # printed charges, as a treasure's
    # A record that comes with another one (tools/build_typed_mechanics_authority.py base_ability_sources.json): the Flower
    # Aspect's Fragrance with Fragrant Veil, a Treasure Set's own entry with the piece that wakes it.
    ids += [key for key, row in mechanics.items() if row.get("granted_with") and key not in ids and set(row["granted_with"]) & set(ids)]
    ids += path_synergies(owner_sheet, mechanics)
    # "you temporarily know that technique": the one the character chose with such a feature (``holds``), paid in Qi.
    held = {picked(owner_sheet, key): mechanics[key]["holds"] for key in ids if "holds" in (mechanics.get(key) or {})}
    ids += held
    mechanics = {**mechanics, **{part: held_record(mechanics[part], how) for key, how in held.items() for part in mechanics[key].get("split_into", [key])}}
    versions = [mechanics[key]["version"] for key in ids if "version" in (mechanics.get(key) or {})]
    ids += [key for version in versions for key, level in version.get("brings", {}).items() if numbers["cl"] >= level]
    gone = {key for version in versions for word in ("never", "without") for key in version.get(word, ())}
    ids = [child for key in ids for child in ([f"{forms[key]}#{picked(owner_sheet, key)}"] if key in forms else (mechanics.get(key) or {}).get("split_into", [key])) if child not in gone]
    worn = _worn_armor(kit, armor_choice_ac, mods)
    carried = {str(item.get("item_id")) for item in (kit or {}).get("items") or []}  # "with a sling": not there without that weapon
    # A version bound to light clothing restricts the whole Aspect before its passives and upgrades are installed.
    for version in versions:
        if (gate := version.get("equipment")) and worn in gate["excludes_armor"]:
            ids = [key for key in ids if mechanics.get(key, {}).get("aspect_id") != gate["aspect"]]
    if any(key.startswith("insight.") and key not in admitted_insights for key in ids):
        ids = _admit_insight_ids(ids, mechanics, diagnostics, insight_boundaries)
    # Acquisition namespaces can describe the same owned record (including an
    # earned occurrence and its sheet projection). Ownership is an ordered set;
    # occurrence-sensitive providers still read the original owner sheet.
    ids = list(dict.fromkeys(ids))
    mechanics, item_pools = stocked(treasures, mechanics, int(numbers["pb"]))
    from .trades import coin, harvest, maximum_hp
    trades = next((item["record"] for item in owner_items if item["kind"] == "trades"), {"lots": []})
    if "harvest" in trades:
        grown = harvest.into_fight(trades, int(numbers["cl"]), int(numbers["pb"]))
        mechanics = {**mechanics, **grown}
        ids += grown
    trade_costs = {row["trade_cost"] for key in ids if key in mechanics
                   for row in [mechanics[key], *(mechanics[key].get("options") or [])]
                   if row.get("trade_cost")}
    if trade_costs:
        for label in sorted(trade_costs):
            count = harvest.stock(trades, label)
            pool = "resource:item.harvest." + _slug(label)
            item_pools.append({"name": label, "resource_id": pool,
                               "definition": ResourceDefinition(resource_id=pool, initial=count, maximum=max(1, count))})
    # Pay with one piece from the same stock as its ordinary use, or with the printed price.
    if any(mechanics.get(key, {}).get("or_consume") or mechanics.get(key, {}).get("purse") for key in ids):  # "purse": it spends coin in the fight
        silver = coin(kit, trades) // 10
        pool = "resource:item.silver_taels"
        item_pools.append({"name": "Silver Taels", "resource_id": pool,
                           "definition": ResourceDefinition(resource_id=pool, initial=silver, maximum=silver)})
    for key in ids:
        if items := mechanics.get(key, {}).get("or_consume"):
            pieces = [[{"resource": mechanics[item]["name"], "amount": 1}] for item in items if treasures.get(item)]
            mechanics[key] = {**mechanics[key], "cost": [*pieces, *mechanics[key]["cost"]]}
    ids, mechanics = per_charged_item(ids, mechanics, treasures)
    used = _technique_arts(owner_sheet)
    walk_ft = int((_json(stats.get("speed")) or {}).get("walking_ft") or 30)
    mechanics = {**mechanics, **{key: {**row, "area": {**row["area"], "size_ft": walk_ft}} for key, row in mechanics.items()
                                 if (row.get("area") or {}).get("size_ft") == "speed"}}
    from .wheel_moves import fill_form, form_values, read_values
    forms = {name: form for row in mechanics.values() for name, form in row.get("forms", {}).items()}  # what the arts of an Aspect share, whoever uses them
    circuit = None
    if ranks := paths.get("wheels"):
        from .wheel_moves import compile_circuit
        from .table_advance import path_levels
        for path, level in path_levels(owner_sheet).items():
            if not path_keys.PATHS[path]["index"].get("wheels"):
                continue
            cl = min(level, numbers["cl"])
            key = path_keys.sheet_key(owner_sheet, path)
            attack = pb + mods[key]
            stats = {**numbers, "cl": cl, "key_mod": mods[key], "attack_bonus": attack, "save_dc": 8 + attack}
            values = {**form_values(cl, pb), **forms, "$key": key, "$open": ranks["open"], "$foundation": ranks["foundation"],
                      "$ordered": [wheel for wheel in path_keys.PATHS[path]["index"]["wheels"] if wheel in ranks["open"]]}
            ids = [source for source in ids if mechanics.get(source, {}).get("key_only", key) == key
                   and (not (wheel := mechanics.get(source, {}).get("open_wheel")) or wheel in ranks["open"])
                   and (not (seat := mechanics.get(source, {}).get("seated")) or seat in ranks["primary"] + ranks["foundation"])]
            from non_aspect_authority.foundation_mechanics import verified_foundation_records
            foundation = (owner_sheet.get("foundation") or {}).get("foundation_id")
            seats = (verified_foundation_records().get(foundation) or {}).get("seated_wheels", ()) if foundation else ()
            seat = next((wheel for wheel in ranks.get("foundation") or ranks["open"] if wheel in seats), None)
            for source in ids:
                feature = mechanics.get(source, {})
                if seats and feature.get("foundation_id") == foundation:
                    subpath_numbers[source] = stats
                    mechanics[source] = fill_form(feature, values)
                    continue
                if path not in (feature.get("path_id"), feature.get("scales_with")) and not feature.get("wheel_power"):
                    continue
                subpath_numbers[source] = stats
                row = mechanics[source] = fill_form(mechanics[source], values)
                if seat and row.get("move") == seat:
                    row["seated"] = True
                if row.get("scales_with"):
                    by_path[source] = cl
                if row.get("scales_with") or row.get("wheel_power"):
                    for part in _every_row(row):
                        if part.get("options"):
                            part["options"] = [o for o in part["options"] if not o.get("wheel") or o["wheel"] in ranks["open"]]
                        if part.get("effects"):
                            part["effects"] = [e for e in part["effects"] if not e.get("requires_wheel") or e["requires_wheel"] in ranks["open"]]
                if row.get("move") in ranks["center"]:
                    for form in [row, *row.get("options", []), *row.get("answers", [])]:
                        form["paid_form"] = bool(form.get("cost"))
                        form["cost"] = []
                    for block in row.get("blocks", []):
                        block["cost"] = 0
            circuit = compile_circuit(path_keys.PATHS[path]["index"]["wheels"], ranks, ids, mechanics, stats)
    else:
        # A standalone ability has the owner's level but no Wheel circuit, and no Gu that calls it.
        keeps = "gu" in owner_sheet
        values = {**(form_values if keeps else read_values)(numbers["cl"], pb), **forms}
        for source in ids:
            feature = mechanics.get(source, {})
            if feature.get("wheel_power") or feature.get("scales_with") or feature.get("path_id") or not keeps and ("grade" in feature or feature.get("subpath_id")):
                mechanics[source] = fill_form(feature, values)
    for key in ids:
        if cap := mechanics.get(key, {}).get("extra_per_strain"):
            mechanics[key] = copy.deepcopy(mechanics[key])
            mechanics[key]["effects"][0]["on_fail"][0]["dice"]["count"] += min(cap, len(trades.get("harvest", {}).get("named", {})))
    roster = None
    if "gu" in owner_sheet:
        from . import living_sources
        roster = living_sources.compile_stock(owner_sheet, ids, mechanics, numbers, mods, subpath_numbers, authority["living_aspects"])
    mechanics = with_picks(ids, mechanics, owner_sheet)
    # What a technique is made of, forged or out of a manual: the art itself, not what else its owner has built into it.
    as_printed = {**mechanics, **{key: fill_form(with_parts(mechanics[key], mechanics), values) for key in used if key in mechanics}}
    forge_arts = with_repeats(sorted(used), as_printed)
    ids, mechanics = with_expressions(ids, mechanics, owner_sheet)
    mechanics = {**mechanics, **{key: of_level(mechanics[key], by_path.get(key, int(numbers["cl"]))) for key in ids if key in mechanics}}
    from .mythic import Dao

    dao = Dao(owner_sheet, ids, mechanics, int(numbers["cl"]), authority.get("aspect_names") or {})
    if circuit and dao.leading and circuit["numbers"]["cl"] >= 21:
        if circuit.get("river"):
            circuit["territory"] = dao.territory_of(dao.leading)[1]
        dao.decree_move = circuit.get("decree")
        for source in circuit["moves"]:
            for effect in _every_row(mechanics[source]):
                if effect.get("dao_types"):
                    effect["damage_types"] = list(dict.fromkeys([*effect["damage_types"], *dao.types]))
    realm_gifts = {row["mechanic_id"]: row for row in dao.gifts()}
    mechanics, ids = {**mechanics, **dao.path_gifts(), **realm_gifts}, [*ids, *realm_gifts]
    ids, mechanics = while_active(ids, upgraded(ids, with_added(ids, mechanics, int(numbers["cl"])), int(numbers["cl"])), int(numbers["cl"]))
    ids, mechanics = with_imprints(ids, mechanics)
    mechanics = with_repeats(ids, mechanics)
    mechanics = inward(ids, mechanics, owner_sheet)
    # "While wearing your Fitted Armor": the ability is not there without it ("medium_or_heavy": without that armor).
    ids = [key for key in ids if not (need := ((mechanics.get(key) or {}).get("activation") or {}).get("requires_armor"))
           or worn and (need is True or worn in ("medium", "heavy"))]
    ids = [key for key in ids if ((mechanics.get(key) or {}).get("activation") or {}).get("requires_weapon", "") in {"", *carried}]
    from . import immortal

    # An Immortal Art is one more ability, written from its design and from the ability it is built on.
    who = {"cl": int(numbers["cl"]), "pb": pb, "mod": int(numbers["key_mod"]), "pool": max(pools.values()),
           "major": [aspect for aspect, gifts in dao.daos.items() if "Dao Body" in gifts]}
    if only_owned:
        return {"mechanics": {**{key: mechanics[key] for key in ids if key in mechanics}, **immortal.held(owner_sheet, mechanics)}, "who": who,
                "numbers": numbers, "actor_numbers": {**numbers, "ability_mods": mods}, "weapons": equipment.weapons, "aspect_names": authority["aspect_names"]}
    arts = immortal.arts(owner_sheet, mechanics, who, ids)
    from . import manuals

    taught = manuals.worlds(owner_sheet, as_printed, int(numbers["cl"]))
    arts.update(manuals.records(owner_sheet, taught))
    mechanics, ids = {**mechanics, **arts}, [*ids, *arts]
    territories = {row["mechanic_id"]: row for row in dao.territories(mechanics)}  # last: an art is made of the Domain itself
    mechanics, ids = {**mechanics, **territories}, list(dict.fromkeys([*ids, *territories]))
    owner_sheet, skill_features = compiled_skill_sheet(owner_sheet, ids, mechanics, mods, pb, diagnostics)
    stats = owner_sheet["ability_scores_and_statistics"]
    # Every other named pool the character's abilities use (owner 2026-09-26); from here on the Foundation's pool
    # and these are matched alike (``_named_list``).
    named_pools = _named_pools(ids, mechanics, typed_resources, numbers, foundation_resource, authority.get("aspect_names"))
    if trade_costs:
        named_pools = [pool for pool in named_pools if pool["name"] not in trade_costs]
    if second := owner_sheet.get("second_foundation"):
        pool = _foundation_resource({"foundation": second})
        named_pools = [row for row in named_pools if row["name"] != pool["name"]] + [pool]
    named_pools += [*item_pools, *({"name": name, "resource_id": (pool := "resource:named." + _slug(name)), "definition": ResourceDefinition(resource_id=pool, initial=most, maximum=most)}
                                   for name, most in (own.get("own_pools") or {}).items())]
    resources += [row["definition"] for row in named_pools]
    foundation_resource = [*([foundation_resource] if foundation_resource else []), *named_pools] or None
    mechanics, offered = offer_riders(ids, mechanics, primary, pools, foundation_resource)  # a menu's option may cost any of these pools
    skipped: dict[str, list[str]] = {"reaction": [], "passive": [], "not_typed": [], "not_in_authority": []}
    # Passives and reactions with a building block (combat/rules/feature_blocks.json).
    from .typed_reactions import compile_blocks

    from .forged import event_reactions
    forged_counters = event_reactions(owner_sheet, forge_arts)
    mechanics = {**mechanics, **forged_counters}
    blocks = compile_blocks([*ids, *forged_counters], pb=pb, key_mod=int(numbers.get("key_mod") or 0), cl=int(numbers.get("cl") or 1),
                            saves={ability: mods.get(ability, 0) for ability in ABILITIES},
                            resource_ids={**RESOURCE_IDS, **({"foundation": own_pool["resource_id"]} if (own_pool := _foundation_resource(owner_sheet)) else {})},
                            armor=_worn_armor(kit, armor_choice_ac, mods), shield=_carries_shield(kit, owner_items), mechanics=mechanics,
                            build_choices=(owner_sheet.get("path_and_subpath") or {}).get("feature_build_choices") or {},
                            numbers_by_source=subpath_numbers, character_numbers=numbers)
    fields = [(key, mechanics[key]["field_rules"]) for key in ids if mechanics.get(key, {}).get("field_rules")]
    if fields:
        field = {"block": "field_rules", "cl": numbers["cl"], "cuts": []}
        for source, grants in fields:
            if (kinds := grants.get("pickups_of")) and kinds not in ids:  # it grows another ability's pickups, without the first ones
                grants = {**{name: value for name, value in mechanics[kinds]["field_rules"].items() if name != "scatter"}, **grants}
            field.update(grants)
            field.update({name+"_source": source for name in grants})
            if mechanics[source]["activation"]["economy"] == "passive":
                blocks["automated"].append(source)
        for key in ids:
            row = mechanics.get(key, {})
            if field.get("waive_mark") and (row.get("target") or {}).get("waivable"):
                mechanics[key] = {**row, "target": {"kind": "enemy"}}
            if row.get("field_strike"):
                field["cuts"].append(key)
        field["feature_id"] = fields[0][0]
        blocks["passives"].append(field)
    if roster:
        blocks["passives"].append(roster)
        for family in {i["family"] for i in roster["stock"].values() if i.get("cheaper")}:
            blocks["passives"].append({"block": "path_rider", "kind": "technique_cheaper", "feature_id": family,
                "of": [i["kind"] for i in roster["stock"].values() if i["family"] == family],
                "pools": [living_sources.POOL], "amount": 1, "minimum": 1})
    if circuit:
        blocks["passives"].append(circuit)
    blocks["passives"] = reach_of_rules(blocks["passives"], mechanics)
    blocks["automated"].extend([*skill_features, *offered])

    from .source_compilation import compile_passives
    blocks["passives"] = compile_passives(blocks["passives"],
        {"owned_ids": ids, "numbers": numbers, "mechanics": mechanics}, subpath_numbers)
    always_on_ac, armor_choice_ac = armour.sheet_ac_bonuses(owner_sheet, kit, mods, blocks["passives"])
    # Features that print "your Armor Class equals ..." state an alternate calculation, not a bonus (owner
    # amendment R1), so they are resolved here and handed to armour.armor_class to choose between instead of
    # being added to the calculation the sheet already chose. Inert without such a feature.
    alternate_ac = armour.alternate_ac_calculations(blocks["passives"], mods)
    if roster and "ac" in roster and not _worn_armor(kit, armor_choice_ac, mods) and not _carries_shield(kit, owner_items):
        alternate_ac.append(roster["ac"])
    # Hand-made rows carry only a feature id; the fight log names them ("Stamina Guard", not the raw id).
    for row in [*blocks["reactions"], *blocks["passives"]]:
        if row.get("block") == "aura" and (subject := mechanics.get(row["feature_id"], {}).get("aura_subject")):
            for benefit in row["inside"]:
                benefit["subject"] = subject
        if not row.get("name") and row.get("feature_id") in mechanics:
            row["name"] = mechanics[row["feature_id"]]["name"]
    potency = next((row for row in blocks["passives"] if row["block"] == "technique_potency"), None)
    # Extra Attack sets the attacks per Attack action; on-hit passives (e.g. Conductive Strike) ride every qualifying hit.
    attacks = max([1, *(row["attacks"] for row in blocks["passives"] if row["block"] == "extra_attack")])
    on_hit_passives = [row for row in blocks["passives"] if row["block"] == "on_hit_damage"]

    def passive_on_hit(kind: str) -> list[dict[str, Any]]:
        rows = []
        for row in on_hit_passives:
            if kind not in row["attack_kinds"]:
                continue
            count, _, sides = str(row["dice"]).lower().partition("d")
            # ``damage_types`` lists the kinds the hit may carry (the player's pick: typed_executor.choose_damage_type);
            # ``requires_self`` is the own-HP state the feature is printed "while" (combat/ext/self_hp_state.py).
            effect = {"type": "damage", "flat": row["bonus_value"], "damage_types": row.get("damage_types") or [row["damage_type"]],
                      "source_feature": row["feature_id"]}
            if row.get("requires_self"):
                effect["requires_self"] = row["requires_self"]
            if row.get("owner_chooses_type") and len(effect["damage_types"]) > 1:
                # The owner picks the type of each hit (typed_executor.owner_damage_type), named for the prompt.
                effect["owner_chooses_type"] = True
                effect["source_name"] = str(row.get("name") or row["feature_id"])
            if count.isdigit() and sides.isdigit():
                effect["dice"] = {"count": int(count), "sides": int(sides)}
            if row["once_per_turn"]:
                effect["once_per_turn"] = row["feature_id"]
            rows.append(effect)
        return rows

    def on_hit_average(rows: list[dict[str, Any]]) -> int:
        """Average extra damage per Attack action (once-per-turn rows count once)."""
        total = 0
        for row in rows:
            dice = row.get("dice") or {}
            each = int(dice.get("count") or 0) * (int(dice.get("sides") or 0) + 1) // 2 + int(row.get("flat") or 0)
            total += each * (1 if row.get("once_per_turn") else attacks)
        return total

    # Weapon attacks: every weapon the kit carries.
    # Whether a shield takes the hand a Versatile weapon needs is the shared hand model's question, not a
    # second one here: the die is compiled for the character as compiled (a carried shield occupies a hand),
    # and combat/ext/hand_occupancy.py's versatile_die_sides() then follows the hands actually free at play --
    # both directions, so dropping that shield restores the two-handed die.
    shield = _carries_shield(kit, owner_items)
    aspects = {*((owner_sheet.get("aspects_and_talents") or {}).get("aspect_record_ids") or [])}
    from . import furnace

    lent = furnace.gifts(owner_items or [])
    ids, mechanics = [*ids, *lent], {**mechanics, **lent}
    owned_ids = list(ids)
    own_weapon_actions = equipment.weapons
    weapons = [entry["row"] for entry in own_weapon_actions]
    proficient = _weapon_proficiency(owner_sheet, owned_ids, weapons)
    own_count = len(weapons)
    taken = [dict(row["row"], held_from=row["owner_action"], holder=row.get("holder")) for row in held_weapons or [] if isinstance(row, dict) and row.get("row")]
    # A weapon taken mid-fight uses the character's own training, never a creation-time "choose" pick.
    proficient += _weapon_proficiency(owner_sheet, owned_ids, taken, choices=False)
    # "made_weapon": a weapon an ability shapes, compiled like the character's own and in hand only while its state stands.
    made = [{**row, "refinement": 0, "enchantments": [], "treasure": False, "key": "", "made_by": made_row}
            for made_row in blocks["passives"] if made_row["block"] == "made_weapon" and made_row.get("weapon")
            for row in _weapon_rows({"items": [{"item_id": made_row["weapon"]}]})] + [
            # "own": each weapon of its own of that kind, as the ability changes it.
            {**row, "made_by": {**made_row, "name": f"{made_row['name']} ({row['name']})", "own_weapon": index}}
            for made_row in blocks["passives"] if made_row["block"] == "made_weapon" and made_row.get("own")
            for index, row in enumerate(weapons[:own_count]) if made_row["own"] in str(row["name"]).lower()] + [
            # "drawn": each weapon the others have in hand, as a plain weapon of its kind, one blow at a time (weapon_delivery.drawable).
            {**row, "refinement": max(row["refinement"], made_row["drawn"]["refinement"]), "enchantments": [], "treasure": False, "key": "", "held_from": None,
             "made_by": {**made_row, "name": f"{row['holder']}'s {row['name']}", "own_weapon": f"drawn{index}", "drawn": {**made_row["drawn"], "weapon": row["held_from"]}}}
            for made_row in blocks["passives"] if made_row["block"] == "made_weapon" and made_row.get("drawn")
            for index, row in enumerate(taken)]
    proficient += _weapon_proficiency(owner_sheet, owned_ids, made, choices=False)
    weapons = [*weapons, *taken, *made]
    trainings = [row for row in blocks["passives"] if row["block"] == "weapon_training"]
    if any(row.get("one_handed") for row in trainings):  # a two-handed melee weapon in one hand
        weapons = [row if re.search(r"\bRange \d", row["properties"]) or "ammunition" in row["properties"].lower() else
                   {**row, "properties": re.sub(r"(?<![\w-])Two-Handed(?:, )?(?![\w-])", "", row["properties"])} for row in weapons]
    # Each own weapon's kind, for talents that attack with "a melee/ranged/thrown weapon" or "an axe weapon" (below).
    weapon_kinds: list[dict[str, Any]] = []
    # Light or Paired weapons: after
    # an Attack action with one, a Bonus Action attack with a different one -- or with a Paired weapon's twin.
    twin_form = next((r["form"] for r in blocks["passives"] if r.get("kind") == "twin_body_form"), None) if "tianxia.aspect.dual_wielding" in aspects else None
    body_twin_ok = bool(twin_form and (twin_form == "unarmed_strike" or any(r.get("block") == "natural_weapon" and r["feature_id"].split(".")[-1] == twin_form for r in blocks["passives"])))
    # Dual Wielding's Greater Blades: any one-handed melee weapon without Two-Handed counts as Light for pairing.
    greater_blades = "TAL_DUAL_WIELDING_GREATER_BLADES" in ids
    # Mixed Defense: a one-handed melee weapon also pairs with a one-handed ranged or thrown one.
    mixed = any(row.get("pairs_ranged") for row in blocks["passives"]) and any(
        re.search(r"\b(?:Range|Thrown) \(?(?:Range )?\d", weapon["properties"]) and not _has_property(weapon["properties"], "Two-Handed") for weapon in weapons[:own_count])
    pairable = [index for index, weapon in enumerate(weapons) if index < own_count and (_has_property(weapon["properties"], "Light")
                or _has_property(weapon["properties"], "Paired") or (greater_blades and _one_handed_melee(weapon))
                or (mixed and not _has_property(weapon["properties"], "Two-Handed")))]
    ambidexterity, paired_rhythm = "TAL_DUAL_WIELDING_AMBIDEXTERITY" in ids, "TAL_DUAL_WIELDING_PAIRED_RHYTHM" in ids
    # Dual Wielding Pair and Rhythm talents.
    synchronous, following, tandem = ("tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#synchronous_accuracy" in ids, "tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#following_strike" in ids,
                                      "TAL_DUAL_WIELDING_TANDEM_OFFENSIVE" in ids)
    partners = [*pairable, "body"] if body_twin_ok and greater_blades else pairable
    offhand_flag = lambda index: f"offhand:{index}"  # noqa: E731
    follow_ups = [row for row in blocks["passives"] if row["block"] == "follow_up_attack"]
    skilled = _weapon_proficiency(owner_sheet, [], weapons, choices=False) if trainings else []
    rules = _weapon_rules()
    weapon_abilities = {
        index: _attack_ability(("STR", "DEX") if "finesse" in weapon["properties"].lower() else ("STR",),
                              sheet=owner_sheet, owned_ids=owned_ids, mods=mods, source=weapon["item_id"], kind="weapon")
        for index, weapon in enumerate(weapons)
    }
    for index, weapon in enumerate(weapons):
        properties = weapon["properties"]
        special = weapon_specials().get(weapon["item_id"]) or {}
        printed_damage = str(special.get("damage") or weapon["damage"])  # e.g. the rope dart's 1d2 (owner 2026-09-26)
        ability = weapon_abilities[index] if (weapon.get("made_by") or {}).get("ability") != "key" else path_keys.sheet_key(owner_sheet)
        dice, damage_type = _dice(printed_damage)
        # Versatile: the two-handed die unless a shield takes the other hand. The shield
        # question is the shared hand model's, not a second one here: this compiles the die for the character
        # as equipped (a carried shield occupies a hand), and combat/ext/hand_occupancy.py's versatile_die_sides()
        # follows the hands actually free at play in both directions -- so dropping that shield restores the
        # two-handed die and picking one up returns to the ordinary one.
        versatile = re.search(r"Versatile \(?(\d+)d(\d+)", properties)
        two_handed_versatile = bool(versatile and not shield)
        if two_handed_versatile:
            dice = DiceSpec(count=int(versatile.group(1)), sides=int(versatile.group(2)), modifier=0)
        dice, trained_hit, trained_damage = _trained(trainings, weapon["item_id"].split(".")[-1], dice, skilled=bool(skilled and skilled[index]))
        bonus = mods.get(ability, 0) + weapon["refinement"] + trained_damage
        to_hit = (pb if proficient[index] else 0) + mods.get(ability, 0) + weapon["refinement"] + trained_hit
        # "Thrown 20/60" or a bow's "Range 150/600": a ranged attack out to the long range, with Disadvantage past
        # the normal one (typed_executor.block_attack).
        thrown = re.search(r"(?:Thrown|Range) (\d+)/(\d+)", properties)
        normal_ft, long_ft = (int(thrown.group(1)), int(thrown.group(2))) if thrown else (None, None)
        # A Thrown weapon of a melee class (a dagger, an axe) also strikes in melee (owner 2026-09-26); a bow, a
        # sling or a ranged-only thrown weapon does not.
        from factory_authoring.starting_kits import _authorities

        # A book row without a proficiency class (the simple Spear, duan qiang) is judged by its attack_kind: a spear
        # strikes in melee as well as thrown, so it must not become a ranged-only, thrown-and-lost attack.
        book_row = _authorities()[1].get(weapon["item_id"]) or {}
        weapon_class = str(book_row.get("proficiency_class") or "").lower()
        melee_kind = str(book_row.get("attack_kind") or "").lower() == "melee"
        also_thrown = bool(thrown) and "thrown" in properties.lower() and ("melee" in weapon_class or (not weapon_class and melee_kind))
        profile = item_profile(weapon, mechanics)
        if thrown and "thrown" in properties.lower():
            normal_ft, long_ft = normal_ft * profile.get("thrown_times", 1), long_ft * profile.get("thrown_times", 1)
        elif thrown:  # a bow, crossbow or sling
            normal_ft += profile.get("ranged_add_ft", 0)
        # Loading: one shot per action whatever Extra Attack allows. Heavy: Disadvantage without Strength 13 (melee)
        # or Dexterity 13 (ranged), as does Treasury and Armory's "Strength 13" (2024 rules).
        drawn = (weapon.get("made_by") or {}).get("drawn")
        count = 1 if drawn or _has_property(properties, "Loading") else attacks
        needs = "DEX" if _has_property(properties, "Heavy") and "ammunition" in properties.lower() else \
            "STR" if _has_property(properties, "Heavy") or "strength 13" in properties.lower() else None
        clumsy = bool(needs and scores.get(needs, 10) < 13)
        held_from, made_by = weapon.get("held_from"), weapon.get("made_by")
        if made_by:
            action_id = f"action:typed.{short}.made.{made_by.get('while', '')}{made_by.get('own_weapon', '')}"
            weapon = {**weapon, "name": made_by["name"]}
        elif held_from:  # another fighter's weapon, usable only while held
            action_id = f"action:typed.{short}.weapon.held.{re.sub(r'[^a-z0-9]+', '_', held_from.split('action:typed.')[-1].lower())}"
        else:
            from weapon_requirements import weapon_delivery_flags

            action_id = own_weapon_actions[index]["owner_action"]
            weapon_kinds.append({"action_id": action_id, "name": str(weapon["name"]), "item_id": weapon["item_id"],
                                 **weapon_delivery_flags({**book_row, "properties": properties}), "proficient": proficient[index],
                                 "properties": properties,
                                 # A weapon a Qualifying Pair is made of (Cyclone Cut's "each weapon in your Qualifying Pair").
                                 "pairable": index in pairable and (mixed or _one_handed_melee(weapon))})
        part_hits = weapon_hits(weapon, mechanics)
        extra_hits = passive_on_hit("weapon")
        save_dc = 8 + pb + mods.get(ability, 0)  # a mastery's or maneuver's save, as in the 2024 masteries
        reach = profile.get("reach_ft") or int(special.get("reach_ft") or 0) or _melee_reach(properties)
        # The weapon's mastery: the 2024 property of its nearest 5e weapon, on every attack with it.
        mastery = special.get("mastery") if _mastery_allowed(rules, weapon["item_id"], proficient[index], aspects) else None
        mastery_hits, mastery_misses = _mastery_effects(mastery, mods.get(ability, 0), _weapon_damage_types(printed_damage)[0])
        on_hit = [{"type": "damage", "weapon_damage": True}, *part_hits, *extra_hits, *mastery_hits,
                  *((made_by or {}).get("on_hit") or [])]
        opens = [offhand_flag(other) for other in partners if index in pairable
                 and (other != index or _has_property(properties, "Paired"))]
        # The normal attack, plus one button per maneuver the weapon allows:
        # the Attack action's hits deal their damage and the first one also tries the maneuver (only one maneuver per Attack action).
        variants = [(action_id, f"{weapon['name']} attack", [], {}, EconomyKind.ACTION, {})]
        if also_thrown:
            variants.append((f"{action_id}#thrown", f"{weapon['name']} thrown", [], {"option_of": action_id, "option_label": "Thrown"},
                             EconomyKind.ACTION, {}))
        # An Aspect's own maneuver for every melee weapon (Brute's Disarm).
        granted = [name for aspect, names in (rules.get("aspect_maneuvers") or {}).items() if aspect in aspects for name in names] \
            if (not thrown or also_thrown) else []
        for name in dict.fromkeys([*(special.get("maneuvers") or []), *granted]):
            maneuver = (rules.get("maneuvers") or {}).get(name)
            if not maneuver or not _meets(maneuver.get("requires") or rules.get("maneuver_requires"), proficient[index]):
                continue
            variants.append((f"{action_id}#{re.sub(r'[^a-z0-9]+', '_', name.lower())}", f"{weapon['name']} attack: {name}",
                             [_maneuver_effect(maneuver)], {"option_of": action_id, "option_label": name}, EconomyKind.ACTION, {}))
        methods = []
        if "tianxia.aspect.weapons" in aspects:
            granted = {name for row in blocks["passives"] if row["block"] == "weapon_method" for name in row["grants"]}
            methods = _weapon_methods(rules, weapon["item_id"], properties, granted)
            # Way of Weapons, Apply Weapon Method: one method per turn that fits the weapon's tags (major: Martial Focus).
            for name, method in methods:
                rider = _method_rider(name, method, damage_type=_weapon_damage_types(printed_damage)[0], key=action_id)
                variants.append((f"{action_id}#method_{re.sub(r'[^a-z0-9]+', '_', name.lower())}", f"{weapon['name']} attack + {name}",
                                 [rider], {"option_of": action_id, "option_label": name}, EconomyKind.ACTION,
                                 {"blocked_by_turn_flag": "weapon_method",
                                  **({"requires_resource": {RESOURCE_IDS["martial_focus"]: 1}} if method.get("kind") == "major" else {})}))
        if not held_from and not made_by and index in pairable and any(other != index or _has_property(properties, "Paired") for other in partners):
            # Nick: the Light weapon's extra attack is part of the Attack action instead of a Bonus Action.
            answer_name = f"{weapon['name']} {'Paired Strike' if 'tianxia.aspect.dual_wielding' in aspects else 'off-hand attack'}"
            variants.append((f"{action_id}#offhand", answer_name, [], {},
                             EconomyKind.NONE if mastery == "Nick" else EconomyKind.BONUS_ACTION, {}))
            if ambidexterity:  # Martial Focus moves it into the Attack action and adds the ability modifier to its damage
                variants.append((f"{action_id}#offhand_ambidexterity", f"{answer_name} (Ambidexterity)", [], {},
                                 EconomyKind.NONE, {"requires_resource": {RESOURCE_IDS["martial_focus"]: 1}, "spend_focus": True}))
            if synchronous:
                # Synchronous Accuracy: after a Lead Weapon attack of the Attack action misses, expend Martial Focus and the
                # Paired Strike is two attacks with the Answering Weapon; once per turn.
                variants.append((f"{action_id}#offhand_synchronous", f"{answer_name} x2 (Synchronous Accuracy)", [], {},
                                 EconomyKind.NONE if mastery == "Nick" else EconomyKind.BONUS_ACTION,
                                 {"requires_resource": {RESOURCE_IDS["martial_focus"]: 1}, "spend_focus": True, "attack_count": 2,
                                  "requires_turn_flags": ["pair:lead_missed"], "blocked_by_turn_flag": "pair:synchronous_used",
                                  "marks_used": ["pair:synchronous_used"]}))
            for row in blocks["passives"]:
                if row["block"] == "paired_strike":  # another way to use it: more attacks, or its own effects instead of one
                    variants.append((f"{action_id}#offhand_{re.sub(r'[^a-z0-9]+', '_', row['name'].lower())}", f"{answer_name} ({row['name']})", [], {},
                                     EconomyKind.NONE if mastery == "Nick" else EconomyKind.BONUS_ACTION,
                                     {"attack_count": int(row.get("count") or 1), "instead": row.get("effects"),
                                      **({"requires_resource": {RESOURCE_IDS["martial_focus"]: 1}, "spend_focus": True} if row.get("focus") else {})}))
            if following:
                # Following Strike: one more Answering Weapon attack after the Paired Strike, at a different enemy, once a
                # Lead Weapon has hit this turn. It is not itself a Paired Strike.
                variants.append((f"{action_id}#following", f"{weapon['name']} Following Strike", [], {}, EconomyKind.NONE,
                                 {"requires_turn_flags": ["pair:paired_target", "pair:lead_hit"], "blocked_by_turn_flag": "pair:following_used",
                                  "following_strike": True, "marks_used": ["pair:following_used"], "answer_damage": True}))
        paired_states = _pair_in_state(blocks["passives"], weapons, pairable, index, dice)
        for row in follow_ups:
            # "When you take the Attack action with a ranged weapon, one more attack as a Bonus Action" (Barrage and its talents).
            if row["with"] == "unarmed" or row["with"] == "ranged" and not thrown or row["with"] == "melee" and thrown and not also_thrown:
                continue
            variants.append((f"{action_id}#follow_up_{row['feature_id'].rsplit('.', 1)[-1].lower()}{row.get('count') or ''}", f"{weapon['name']}: {row['name']}", [], {},
                             EconomyKind.BONUS_ACTION,
                             {"requires_turn_flag": f"attacked:{row['after']}", "attack_count": int(row.get("count") or 1), "follow_up": row,
                              **({"requires_condition": f"condition:typed.state.{row['while']}"} if row.get("while") else {}),
                              **({"requires_resource": {RESOURCE_IDS["martial_focus"]: 1}, "spend_focus": True} if row.get("focus") else {})}))
        for variant_id, display_name, maneuver, labels, economy, extra in variants:
            follow_up = extra.get("follow_up")
            offhand = "#offhand" in variant_id
            answering = offhand or bool(extra.get("answer_damage"))
            ranged = follow_up["with"] == "ranged" if follow_up else bool(thrown) and (not also_thrown or variant_id.endswith("#thrown"))
            # The off-hand attack adds no ability modifier to its damage unless it is negative (2024 Light) or Ambidexterity adds it.
            unmodified = not follow_up["ability_damage"] if follow_up else answering and not variant_id.endswith("#offhand_ambidexterity")
            damage_bonus = (min(0, mods.get(ability, 0)) + weapon["refinement"] + trained_damage) if unmodified else bonus
            if follow_up and follow_up.get("add_pb"):
                damage_bonus += pb
            attack = {"type": "attack", "attack_kind": "weapon", "count": int(extra.get("attack_count") or (1 if answering else count)),
                      "on_hit": [*copy.deepcopy(on_hit), *maneuver], **({"on_miss": copy.deepcopy(mastery_misses)} if mastery_misses else {})}
            shots = [attack]
            if follow_up and follow_up.get("others"):  # as many more shots, each at another enemy
                shots.append({"type": "extra_targets", "who": "hostile", "count": follow_up["others"], "exclude_first": True,
                                "allow_decline": True, "effects": [copy.deepcopy(attack)]})
            attack_opens = [] if offhand or follow_up else [
                *opens, *([f"attacked:{'ranged' if ranged else 'melee'}"] if follow_ups and economy == EconomyKind.ACTION else [])]
            typed = {
                "effects": copy.deepcopy(extra.get("instead")) or shots,
                "numbers": {**numbers, "attack_bonus": to_hit, "save_dc": save_dc},
                "weapon": {"damage": {"count": dice.count, "sides": dice.sides, "modifier": damage_bonus}, "damage_type": damage_type,
                           "damage_types": list(dict.fromkeys([*_weapon_damage_types(printed_damage), *((made_by or {}).get("damage_types") or [])])),
                           "ability": ability, "ability_modifier": mods.get(ability, 0), "properties": properties,
                           "implement_id": weapon["item_id"], "key": weapon["inventory_key"], "weapon_family": weapon.get("weapon_family"),
                           # Delivery is per compiled variant: a thrown melee
                           # weapon has both a melee attack and a ranged throw.
                           "attack_delivery": "ranged" if ranged else "melee",
                           "omits_ability_damage": unmodified,
                           **({"in_state": [{**held, "damage": {**held["damage"], "modifier": bonus if held.get("ability") else damage_bonus}} for held in paired_states
                                            if offhand or not held.get("ability")]} if paired_states else {}), **({"refinement": weapon["refinement"]} if weapon["refinement"] else {}), **({"reroll_ones": True} if profile.get("reroll_ones") else {})},
                "duration": {"kind": "instant"}, "range_ft": normal_ft if ranged else None, "long_range_ft": long_ft if ranged else None,
                **({"weapon_methods": [name for name, _method in methods]} if methods else {}),
                "source": weapon["item_id"], **({"made_by": made_by["feature_id"]} if made_by else {}), **labels, "proficient": proficient[index], "mastery": mastery,
                **({"disadvantage": "Heavy"} if clumsy else {}), **({"opens": attack_opens} if attack_opens else {}),
                **({"uses": [offhand_flag(index)], "paired_name": weapon["name"]} if offhand else {}),
                **({"pair_role": "answer" if offhand else "lead", "paired_rhythm": paired_rhythm} if index in pairable and not extra.get("answer_damage") and not follow_up else {}),
                # Tandem Offensive: a Lead hit while holding Martial Focus lends its numeric bonus to the Answering Weapon.
                "magic_bonus": int(weapon["refinement"] or 0), **({"tandem": True} if tandem and index in pairable else {}),
                **({"marks_used": list(extra["marks_used"])} if extra.get("marks_used") else {}),
                # Ability-owned weapon traits use the general plug-in seam.
                "mundane": not weapon["refinement"] and not weapon["enchantments"] and not made_by,
            }
            if follow_up:
                from .event_filters import suits

                needs = _listed((mechanics[follow_up["feature_id"]].get("activation") or {}).get("needs"))
                if any(state.startswith("wielding ") and not suits(typed, set(state[9:].split(","))) for state in needs):
                    continue
                if needs:
                    extra["needs"] = needs
            from .loadout import traits as thrown_traits

            traits = thrown_traits({"owned_ids": ids, "weapon": weapon, "typed": typed,
                                    "actor_id": actor_id, "action_id": variant_id,
                                    "returns": profile.get("returns")})
            if traits is not None:
                typed.update(traits)
            if extra.get("spend_focus"):  # Ambidexterity: the Martial Focus is expended when it is used
                typed["effects"].insert(0, {"type": "spend_resource", "resource_id": RESOURCE_IDS["martial_focus"], "flat": 1, "applies_to": "self"})
            per_hit = (dice.count * (dice.sides + 1)) // 2 + damage_bonus + sum(
                (row["dice"]["count"] * (row["dice"]["sides"] + 1) // 2
                 if row.get("type") == "damage" and row.get("dice") else int(row.get("expected_damage") or 0))
                for row in [*part_hits, *((made_by or {}).get("on_hit") or [])])
            actions.append(ActionDefinition(
                source_definition_id=variant_id, display_name=display_name, owner_id=actor_id,
                economy=economy, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                range_ft=long_ft if ranged else reach,
                parameters={"typed": typed, "expected_damage": attack["count"] * per_hit + on_hit_average(extra_hits),
                            **({"requires_turn_flag": offhand_flag(index), "blocked_by_turn_flag": "pair:committed"} if offhand else {}),
                            **({"requires_held_weapon": held_from} if held_from else {}),
                            **({"requires_hands": 2} if re.search(r"\bTwo-Handed(?: Method)?\b", properties, re.I) or two_handed_versatile else {}),
                            **({"target_requires_state": profile["strikes"]} if profile.get("strikes") else {}),
                            **({"free_primary": True} if economy == EconomyKind.NONE else {}),
                            **{key: value for key, value in extra.items() if key not in ("spend_focus", "attack_count", "marks_used", "answer_damage", "follow_up", "instead")},
                            **({"drawn": drawn, "replaces_attack": 1} if drawn else
                               {"requires_condition": f"condition:typed.state.{made_by['while']}"} if made_by else {})},
            ))
            if follow_up:
                for key in owned_ids:
                    swap = (mechanics.get(key) or {}).get("free_follow_up")
                    if not swap or swap["of"] != follow_up["feature_id"]:
                        continue
                    base, flag = actions[-1], "followed:" + key
                    base.parameters.update(once_a_turn=True, blocked_by_turn_flag=flag, requires_absent_condition="condition:typed.state." + swap["while"])
                    for label, effects in [("Free", shots), (swap["label"], swap["effects"])]:
                        actions.append(base.model_copy(update={"source_definition_id": variant_id + ":" + label, "economy": EconomyKind.NONE,
                            "display_name": display_name + " (" + label + ")", "parameters": {**base.parameters, "free_primary": True,
                            "requires_absent_condition": None, "requires_condition": "condition:typed.state." + swap["while"],
                            "typed": {**typed, "effects": effects}, **({"needs_target": ["hit this turn"]} if effects is not shots else {})}}))
        if held_from or made_by:
            continue
        # Picking the weapon up after a Disarm (offered only then); the AI values it at the weapon's damage.
        actions.append(ActionDefinition(
            source_definition_id=f"{action_id}.pickup", display_name=f"Pick up {weapon['name']}", owner_id=actor_id,
            economy=EconomyKind[str(rules.get("pick_up_economy") or "BONUS_ACTION")], resolution_kind="TYPED", target_kind="SELF",
            parameters={"typed": {"effects": [{"type": "recover_weapon", "weapon": action_id}], "numbers": numbers,
                                  "duration": {"kind": "instant"}, "source": weapon["item_id"]},
                        "expected_damage": count * ((dice.count * (dice.sides + 1)) // 2 + bonus), "requires_disabled_action": action_id},
        ))
    # Escaping a grapple: an Action,
    # the better of Athletics or Acrobatics against the grappler's escape DC. That DC is the owner's printed one, not the
    # 2024 book value: rules_text.json WRESTLING_BASE_WRESTLING_SAVE_DC_AND_ESCAPE_DC sets "8 + Strength modifier +
    # Proficiency Bonus" for both the Wrestling Save DC and the grapple escape DC, and typed_executor stores it on the hold.
    # combat/status_text.py is what shows the number to the player.
    listed_skills = skill_rows(stats, mods)
    skills = {name: row.total for name, row in listed_skills.items()}
    saves = saving_throw_totals(stats, mods, pb)

    def check_bonus(skill: str) -> int:
        return skills.get(canonical_skill_name(skill), mods.get(skill_ability(skill), 0))

    escape_bonus = max(check_bonus("Athletics"), check_bonus("Acrobatics"))
    actions.append(ActionDefinition(  # letting go of a grapple is free (2024), e.g. to move without dragging
        source_definition_id=f"action:typed.{short}.release_grapple", display_name="Release grapple", owner_id=actor_id,
        economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
        parameters={"typed": {"effects": [{"type": "release_grapple"}], "numbers": numbers, "duration": {"kind": "instant"}},
                    "expected_damage": 0, "requires_grappling": True, "free_primary": True},
    ))
    actions.append(ActionDefinition(
        source_definition_id=f"action:typed.{short}.escape_grapple", display_name="Escape grapple", owner_id=actor_id,
        economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="SELF",
        parameters={"typed": {"effects": [{"type": "escape_grapple"}], "numbers": {**numbers, "escape_bonus": escape_bonus},
                              "duration": {"kind": "instant"}},
                    "expected_damage": 1, "requires_condition": "condition:typed.grappled", "basic": True},
    ))

    # Getting through a wall (owner 2026-09-27, combat/rules/terrain.json "breach"): offered only beside one it may try
    # (combat/gate4_engine.py legal_candidates).
    for label, skill, result in (("Force through the wall", "Athletics", "collapse"),
                                 ("Work the Puzzle Wall", "Investigation", "opening"),
                                 ("Open or close the gate", "Athletics", "gate")):
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{short}.wall_{result}", display_name=label, owner_id=actor_id,
            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="SELF",
            parameters={"typed": {"effects": [{"type": "wall_breach", "result": result}],
                                  "numbers": {**numbers, "check_bonus": check_bonus(skill)},
                                  "duration": {"kind": "instant"}},
                        "expected_damage": 0, "requires_wall": result, "basic": True},
        ))

    built: dict[str, dict[str, Any]] = {}  # built key -> the action being built (modifiers change it below)
    # mechanic id -> the built key(s) it compiled to: one key normally, or one per option (owner
    # 2026-09-26) for a "Choose one" ability -- a modifier that names the ability by its printed name
    # (apply_modifiers below) must still find every one of them.
    option_index: dict[str, list[str]] = {}
    owned = [mechanic_id for mechanic_id in dict.fromkeys(ids) if mechanic_id in mechanics]
    generic_reactions: dict[str, dict[str, Any]] = {}  # mechanic id -> generic typed_reactions row
    for mechanic_id in dict.fromkeys(ids):
        mechanic = mechanics.get(mechanic_id)
        if mechanic is None:
            # A source-backed acquisition adapter can name a partial passive
            # whose remaining clauses are absent from typed authority.
            skipped["not_in_authority"].append(next((row["name"] for row in blocks["passives"]
                if row.get("feature_id") == mechanic_id and row.get("name")), mechanic_id))
            continue
        # ``compiled_by_plugin`` keeps a record's real printed economy in R1 for Command 4 while letting
        # its combat plug-in own compilation without emitting a duplicate generic action or reaction.
        button = mechanic["activation"].get("button")  # a button that costs no Action, or a Reaction beside the ability's block
        if mechanic.get("compiled_by_plugin"):
            continue
        # A native source can belong to a lower-attainment or suppressed Path.
        # Use its level for ranges, areas, reaction rows and execution alike.
        source_numbers = subpath_numbers.get(mechanic_id, numbers)
        if stat := mechanic.get("key_ability"):
            source_numbers = {**source_numbers, "key_mod": mods[stat], "attack_bonus": pb + mods[stat],
                              "save_dc": 8 + pb + mods[stat]}
        if bonuses := mechanic.get("more_numbers"):
            source_numbers = {**source_numbers, **{key: source_numbers[key] + value for key, value in bonuses.items()}}
        economy = mechanic["activation"]["economy"]
        if economy == "ritual" and is_rite(mechanic):  # cast before the fight, never in it
            economy = "action"
        reach = mechanic.get("range") or {}
        if primary in (reach.get("feet_by_path") or {}):  # "30 ft (60 ft Qi)": a Path's longer reach
            mechanic = {**mechanic, "range": {**reach, "feet": reach["feet_by_path"][primary]}}
        # What a button lets its user answer afterwards (Patrol: attack whoever crosses the area) is part of the same ability.
        for number, answer in enumerate(mechanic.get("answers") or []):
            compiled = _generic_reaction(mechanic_id, {**mechanic, "cost": [], "use_limit": None, "options": None, **answer}, pb=pb, numbers=source_numbers,
                                         primary=primary, pools=pools, diagnostics=diagnostics, powering=powering,
                                         foundation_resource=foundation_resource, free=bool(answer.get("free")))
            for index, row in enumerate(compiled[0]):
                generic_reactions[f"{mechanic_id}#answer{number}.{index}"] = {**row, "ability_mods": dict(mods), **({"optional": True} if answer.get("free") and (_has_a_price(row) or answer.get("optional")) else {})}
            resources.extend(compiled[1])
        if mechanic_id in blocks["automated"] and not button:
            continue
        if economy == "reaction" or economy not in {"action", "bonus_action"} and not button:
            if economy == "reaction":
                compiled = _generic_reaction(mechanic_id, mechanic, pb=pb, numbers=source_numbers, primary=primary, pools=pools,
                                             diagnostics=diagnostics, powering=powering, foundation_resource=foundation_resource,
                                             free=bool(mechanic.get("free")))
                if compiled is not None:
                    rows, extra, choice_entry = compiled
                    for index, row in enumerate(rows):
                        row["ability_mods"] = dict(mods)  # "+ your Constitution modifier" (typed_reactions _generic_amount formulas)
                        generic_reactions[mechanic_id if index == 0 else f"{mechanic_id}#{index}"] = row
                        if (guard := mechanic.get("guards_for")) and row["kind"] in ("hit", "damaged"):
                            generic_reactions[f"{mechanic_id}#guard{index}"] = {**row, "kind": "ally_" + row["kind"],
                                "mark_on": "subject", "requires_mark": guard["mark"], "range_ft": guard["within_ft"],
                                "effects": [*row["effects"], *guard["then"]]}
                    resources.extend(extra)
                    if choice_entry:
                        choosable.append(choice_entry)
                else:
                    skipped["reaction"].append(mechanic["name"])
            elif (economy == "no_action" or (economy == "passive" and not mechanic.get("modifier"))) and (mechanic.get("free") or (
                    # A costed passive trigger is an optional activation.
                    # Compile its generic row so the activation cost gates the Ask-me window before those effects run.
                    economy == "passive" and bool(mechanic.get("cost"))
                    and bool((mechanic.get("activation") or {}).get("trigger"))
                    and bool(mechanic.get("effects") or mechanic.get("options"))) or any(
                    # bodya 2026-09-29: "hold_at_1hp" added alongside gain_resource/spend_resource -- a no_action
                    # "you would be reduced to 0 HP but are not killed outright" trigger (Body Refining's Blood Pump)
                    # is exactly this same "free printed effect, not a Reaction" shape (its own text says "Action:
                    # None"), and must not compete for the Reaction slot a damage_soak response (Stamina Guard) may
                    # already have spent on the same hit; without this it fell to skipped["passive"] and never fired.
                    isinstance(e, dict) and e.get("type") in ("gain_resource", "spend_resource", "hold_at_1hp") for e in _walk(mechanic.get("effects") or []))):
                # A Foundation's own resource-generation trigger (e.g. Generate Mirror Trace) is a free
                # printed effect, not a Reaction (owner 2026-09-26): compiled the same way as a generic
                # reaction when its trigger is one the engine can run, but flagged "free" so it never
                # costs or requires the Reaction (combat/typed_reactions.py).
                compiled = _generic_reaction(mechanic_id, mechanic, pb=pb, numbers=source_numbers, primary=primary, pools=pools,
                                             diagnostics=diagnostics, powering=powering, foundation_resource=foundation_resource,
                                             free=True)
                if compiled is not None:
                    rows, extra, choice_entry = compiled
                    for index, row in enumerate(rows):
                        row.update(ability_mods=dict(mods), no_reaction=True)  # "+ your Constitution modifier" (typed_reactions _generic_amount formulas)
                        # "free" describes Reaction economy only; a paid one, and one of several uses of the same thing, still needs consent.
                        if _has_a_price(row) or mechanic.get("optional"):
                            row["optional"] = True
                        generic_reactions[mechanic_id if index == 0 else f"{mechanic_id}#{index}"] = row
                        if (guard := mechanic.get("guards_for")) and row["kind"] in ("hit", "damaged"):
                            generic_reactions[f"{mechanic_id}#guard{index}"] = {**row, "kind": "ally_" + row["kind"],
                                "mark_on": "subject", "requires_mark": guard["mark"], "range_ft": guard["within_ft"],
                                "effects": [*row["effects"], *guard["then"]]}
                    resources.extend(extra)
                    if choice_entry:
                        choosable.append(choice_entry)
                else:
                    skipped["passive"].append(mechanic["name"])
            elif not mechanic.get("modifier") and "version" not in mechanic and mechanic_id not in blocks["defended"]:
                skipped["passive"].append(mechanic["name"])
            continue
        options = mechanic.get("options") or []
        from .action_publication import grant_heading
        if grant_heading(mechanic, _rules_text().get(mechanic_id), mechanics):
            # Grant headings must leave before payment variants and augments:
            # an augment can otherwise give a do-nothing parent real effects.
            skipped["not_typed"].append(mechanic["name"])
            continue
        if not mechanic.get("effects") and not options:
            skipped["not_typed"].append(mechanic["name"])
        action_id = f"action:typed.{short}.{mechanic_id}"
        target_kind, range_ft = _target_kind(mechanic, source_numbers.get("cl"))
        costs, extra, choice, other_ways, variable = _costs_and_ways(mechanic, primary, pb, action_id, diagnostics, pools, powering,
                                                                    foundation_resource=foundation_resource)
        resources.extend(extra)
        if choice:
            choosable.append((action_id, mechanic["name"], choice))
        action_numbers = source_numbers
        if potency and (any(resource == potency["resource_id"] for resource, _ in costs) or mechanic.get("path_id") == potency.get("path_id")):
            action_numbers = {**source_numbers, "potency": potency["bonus_value"]}  # e.g. Qi Technique Potency
        if len(options) >= 2 or options and (mechanic.get("one_way") or options[0].get("only_with") or all(effect.get("type") == "on_event" for effect in mechanic.get("effects") or [])):
            # One action per printed option, sharing the base
            # ability's economy/cost/range/area/limits; the all-options action is never compiled, so
            # nothing applies every option at once any more (the bug tonight's tournament found).
            keys = []
            for index, option in enumerate(options):
                option_effects = _variable_spend_effects(name_damage_effects(option.get("effects", mechanic.get("effects")) or [], mechanic["name"]), variable)
                # Each option is aimed by its own effects: an attacking option of a menu whose shared part is empty
                # compiled as an ally-only action (Astra's audit, 2026-09-26).
                option_area = option["area"] if "area" in option else mechanic.get("area")  # its own area first; null = this option has none
                # ... and its own range (rider lane C11: "Range: Spear Line or 90 feet through Spear Light" is one range per option).
                option_range = option.get("range") or mechanic.get("range")
                # The option as the compiler reads it: its own effects, its own area and its own range, so the target
                # point and the area's placement are decided from the same row (never one from the option and one
                # from the ability).
                # Its own cost, and its own "once per Long Rest" where two powers share one heading; else the ability's.
                own_limit = option.get("use_limit")
                option_costs, counters, _pool, option_ways = _costs_and_ways(
                    {**mechanic, "cost": option.get("cost", mechanic.get("cost")), "use_limit": own_limit}, primary, pb,
                    f"{action_id}#opt{index}" if own_limit else action_id, diagnostics, pools, powering,
                    foundation_resource=foundation_resource)[:4] if option.get("cost") is not None or own_limit else (costs, [], None, other_ways)
                resources.extend(counters if own_limit else [])
                option_mechanic = {**mechanic, "effects": option_effects, "area": option_area, "range": option_range,
                                   "target": option.get("target") or mechanic.get("target"),
                                   "duration": option.get("duration") or mechanic.get("duration")}
                target_kind, range_ft = _target_kind(option_mechanic, source_numbers.get("cl"))
                typed = {"effects": option_effects,
                         **({"move": mechanic["move"], "move_source": mechanic_id, "paid_form": option.get("paid_form", bool(option_costs)), "seated": mechanic.get("seated")} if mechanic.get("move") else {}),
                         "numbers": action_numbers,
                         **{key: option[key] for key in ("requires_hearing", "requires_perception") if option.get(key)},
                         **({"other_ally": True} if (option.get("target") or {}).get("other_ally") else {}),
                         "weapon": None, "duration": option_mechanic.get("duration") or {"kind": "instant"},
                         "area": _aimed_area(option_mechanic, source_numbers.get("cl")),
                         "range_ft": range_ft, "source": mechanic_id, "ability": True,
                         "option_of": mechanic_id, "option_label": str(option.get("label") or ""),
                         **({"inward_line": option["inward_line"]} if option.get("inward_line") else {}),
                         **{flag: True for flag in ("ignores_half_cover", "ignores_cover") if option.get(flag)},
                         "aspect": mechanic.get("aspect_id"),
                         **({"hold_at_1hp": mechanic["hold_at_1hp"]} if mechanic.get("hold_at_1hp") else {}),
                         **({"option_from": option["from"]} if option.get("from") else {}),  # the talent that adds this choice
                         # A printed "Prerequisite: CL N+" gate, enforced at admission by activation_requirements.
                         **({"min_cl": int(mechanic["min_cl"])} if mechanic.get("min_cl") else {}),
                         # The printed use limit, carried on the compiled action; options without a
                         # limit of their own share the ability's one limit and counter, exactly as they share its costs above.
                         **({"use_limit": own_limit or mechanic["use_limit"]} if own_limit or mechanic.get("use_limit") else {}),
                         # The typed category tags travel with the action so runtime classifiers
                         # (combat/observer_information.protected_power) read the record's own
                         # category from typed data, not from a printed heading.
                         **({"tags": list(mechanic["tags"])} if mechanic.get("tags") else {})}
                _target_mark(typed, option_mechanic)
                if option.get("drawn_from"):  # a way of paying that needs, or does without, a Source in range
                    typed["drawn_from"] = {**option["drawn_from"], "carried": bool(mechanic.get("source_carried"))}
                if option.get("unless_state"):  # an option not offered while its own state stands
                    typed["unless_state"] = option["unless_state"]
                if option.get("needs"):  # a state its user must be in for this option
                    typed["needs"] = option["needs"]
                typed.update({key: option[key] for key in ("once_group", "one_a_turn", "grown") if option.get(key)})  # options that share one use a turn
                _printed_attack_ranges(typed, {**mechanic, 'range': option_range})
                option_key = f"{mechanic_id}#opt{index}"
                own = option.get("economy") or (option.get("activation") or {}).get("economy")  # an option's own action, beside a rite's too
                if own:
                    typed["own_economy"] = own
                built[option_key] = {"action_id": f"{action_id}#opt{index}", "name": _option_name(mechanic["name"], option.get("label") or ""),
                                     "economy": own or economy, "target_kind": target_kind, "range_ft": range_ft, "costs": list(option_costs),
                                     "typed": typed, "mechanic": {**mechanic, "target": option_mechanic["target"], "duration": option_mechanic["duration"],
                                                                  **({"way_once": option["way_once"]} if option.get("way_once") else {}),
                                                                  **({"activation": {**(mechanic.get("activation") or {}), "economy": own}} if own else {})},
                                     "modifiers": []}
                keys.append(option_key)
                keys += _add_ways(built, option_key, option_ways)  # "Cost: 15 Stamina or 15 CP": a row for each way to pay it
            option_index[mechanic_id] = keys
            continue
        action_effects = _variable_spend_effects(name_damage_effects(mechanic.get("effects") or [], mechanic["name"]), variable)
        typed = {"effects": action_effects, "numbers": action_numbers,
                 **{k: mechanic[k] for k in ("requires_perception", "through_solid") if mechanic.get(k)},
                 **({"other_ally": True} if (mechanic.get("target") or {}).get("other_ally") else {}),
                 **({"move": mechanic["move"], "move_source": mechanic.get("immortal_from", mechanic_id), "paid_form": mechanic.get("paid_form", bool(costs)), "seated": mechanic.get("seated")} if mechanic.get("move") else {}),
                 "weapon": None, "duration": mechanic.get("duration") or {"kind": "instant"},
                 "area": _aimed_area(mechanic, source_numbers.get("cl")),
                 "range_ft": range_ft, "source": mechanic_id, "ability": True,
                 "aspect": mechanic.get("aspect_id"),
                 **({"hold_at_1hp": mechanic["hold_at_1hp"]} if mechanic.get("hold_at_1hp") else {}),
                 **({"inward_line": mechanic["inward_line"]} if mechanic.get("inward_line") else {}),
                 # A printed "Prerequisite: CL N+" gate, enforced at admission by activation_requirements.
                 **({"min_cl": int(mechanic["min_cl"])} if mechanic.get("min_cl") else {}),
                 # The printed use limit, carried on the compiled action.
                 **({"use_limit": mechanic["use_limit"]} if mechanic.get("use_limit") else {}),
                 # Typed category tags, carried for protected_power (see the option row above).
                 **({"tags": list(mechanic["tags"])} if mechanic.get("tags") else {}),
                 **({"text": mechanic["text"]} if mechanic.get("text") else {})}  # an ability its owner made says itself what it does
        _target_mark(typed, mechanic)
        _printed_attack_ranges(typed, mechanic)
        built[mechanic_id] = {"action_id": action_id, "name": mechanic.get("act_name") or mechanic["name"], "economy": economy, "target_kind": target_kind,
                              "range_ft": range_ft, "costs": list(costs), "typed": typed, "mechanic": mechanic, "modifiers": []}
        option_index[mechanic_id] = [mechanic_id, *_add_ways(built, mechanic_id, other_ways)]

    # Forged Techniques (combat/forged.py; owner 2026-09-27): the Base Form carries the Primary Aspect Effect's typed
    # core -- a Strike with the character's weapon, a Burst as an area save, an Aura or Zone left on the map -- with
    # the Secondary Aspect Effects, Augments and Drawbacks applied, at its own activation and CP cost from the Path
    # pool. Each is registered as a mechanic, so weapon delivery and zones treat it like a printed talent.
    from . import forged as forged_rules
    from .action_text import made_from

    forged_table = forged_rules.rules() if owner_sheet.get("forged_techniques") else None
    forged_prices = {}
    for forged_index, technique in enumerate(owner_sheet.get("forged_techniques") or [], 1):
        if not isinstance(technique, dict):
            continue
        name = str(technique.get("name") or "Forged Technique")
        economy = str(technique.get("action_type") or "action").strip().lower().replace(" ", "_")
        if economy == "reaction":
            # A Counter or a Reaction-Activation technique runs as a reaction when its trigger is known (docket 2026-09-28,
            # combat/forged.py as_reaction): the record's own, or its Primary Aspect Effect's printed trigger.
            technique_id = forged_rules.known_as(technique)
            if technique_id in forged_counters:
                continue  # it answers an event: a paid row of its own above
            forged_mechanic = forged_rules.mechanic_for({**technique, "technique_id": technique_id}, forge_arts, forged_table)
            if forged_mechanic:
                forged_prices[forged_index] = forged_mechanic["cost"][0][0]["amount"]
            reaction = forged_rules.as_reaction(technique, forged_mechanic, forge_arts) if forged_mechanic else None
            compiled = _generic_reaction(technique_id, reaction, pb=pb, numbers=numbers, primary=primary, pools=pools, diagnostics=diagnostics,
                                         powering=powering, foundation_resource=foundation_resource) if reaction else None
            if compiled is None:
                skipped["reaction"].append(name)
                continue
            rows, extra, choice_entry = compiled
            for index, row in enumerate(rows):
                generic_reactions[technique_id if index == 0 else f"{technique_id}#{index}"] = {**row, "forged": True, "forged_slot": forged_index}
            resources.extend(extra)
            if choice_entry:
                choosable.append(choice_entry)
            continue
        if economy not in {"action", "bonus_action"}:
            skipped["passive"].append(name)
            continue
        technique_id = forged_rules.known_as(technique)
        mechanic = forged_rules.mechanic_for({**technique, "technique_id": technique_id}, forge_arts, forged_table)
        if mechanic is None or not mechanic.get("effects"):
            skipped["not_typed"].append(name)
            continue
        mechanics = {**mechanics, technique_id: mechanic}
        action_id = f"action:typed.{short}.forged.{hashlib.sha256(technique_id.encode('utf-8')).hexdigest()[:12]}"
        target_kind, range_ft = _target_kind(mechanic, numbers.get("cl"))
        forged_prices[forged_index] = cp = mechanic["cost"][0][0]["amount"]
        pool, choice = _choose_pool(mechanics[mechanic["forged_from"]], action_id, primary, pools, powering) if cp > 0 else (primary, None)
        resource_id = RESOURCE_IDS[pool]
        costs = [(resource_id, cp)] if cp > 0 else []
        if choice:
            choosable.append((action_id, name, choice))
        if any("once per" in str(limit).lower() for limit in technique.get("limits") or []):
            uses = f"resource:uses.{action_id}"
            resources.append(ResourceDefinition(resource_id=uses, initial=1, maximum=1))
            costs.append((uses, 1))
        action_numbers = {**numbers, "potency": potency["bonus_value"]} if potency and cp > 0 and resource_id == potency["resource_id"] else numbers
        typed = {"effects": mechanic["effects"], "numbers": action_numbers,
                 "weapon": None, "duration": mechanic.get("duration") or {"kind": "instant"},
                 "area": _aimed_area(mechanic, numbers.get("cl")),
                 "range_ft": range_ft, "source": technique_id, "ability": True,
                 "aspect": mechanic.get("aspect_id"),
                 **({"requirements": mechanic["requirements"]} if mechanic.get("requirements") else {}),
                 "forged_from": mechanic["forged_from"], "forged_slot": forged_index, "base_form": mechanic["base_form"], "picture": technique.get("picture"), "made_from": made_from(technique)}
        # Preserve printed ownership/limit provenance for opaque forged action
        # IDs. This is descriptive metadata; the existing fight-use policy and
        # costs above remain authoritative. Old bundles are never recompiled.
        limits = [limit.strip() for limit in technique.get("limits") or []
                  if isinstance(limit, str) and limit.strip()]
        if limits:
            typed["use_limit"] = "; ".join(limits)
        if mechanic.get("weapon_delivery"):
            # A Strike is "weapon or unarmed delivery": without a fitting weapon it is an Unarmed Strike (1 + Strength).
            strength = mods.get("STR", 0)
            typed["unarmed_fallback"] = {"attack_bonus": pb + strength, "weapon": unarmed_strike_weapon(strength)}
        # A row like any ability's, so the talents that change abilities (apply_modifiers below) reach it too.
        built[technique_id] = {"action_id": action_id, "name": name, "economy": economy, "target_kind": target_kind,
                               "range_ft": range_ft, "costs": costs, "typed": typed, "mechanic": mechanic, "modifiers": []}

    for trait in blocks["passives"]:
        if trait.get("of") == ["dearest_forged"]:
            count = _insight_record_ids(owner_sheet).count(trait["feature_id"])
            trait["of"] = [f"forged:{i}" for i in sorted(forged_prices, key=forged_prices.get, reverse=True)[:count]]

    # A compiled generic reaction whose printed activation requires a state
    # (activation_requirements.compile_state_requirement). Pure transform over one
    # row; None retains it. Every other reaction keeps the row it compiled to.
    from .technique_interception import compile_state_requirement
    for _reaction_key in list(generic_reactions):
        _reaction_row = generic_reactions[_reaction_key]
        _reaction_mechanic_id = str(_reaction_row.get("feature_id") or "")
        _sealed = compile_state_requirement(_reaction_row,
            {"owner_sheet": owner_sheet, "owned_ids": owned_ids, "numbers": dict(numbers),
             "mechanic_id": _reaction_mechanic_id,
             "mechanic": mechanics.get(_reaction_mechanic_id)})
        if _sealed is not None:
            generic_reactions[_reaction_key] = _sealed

    # A modifier that names a generic reaction (e.g. Draw Past / Hand on the Wrist -> Flowing Response)
    # attaches to it directly: it never enters ``built``, so apply_modifiers below cannot see it
    # (owner 2026-09-25).
    reaction_modifier_rows, reaction_modifier_ids = _attach_reaction_modifiers(generic_reactions, owned, mechanics, set(blocks["automated"]),
                                                                               primary=primary, pools=pools)

    as_written = manuals.built_in(owner_sheet, taught, built, primary, pools, foundation_resource)
    # Talents that change other abilities (owner 2026-09-25): an always-on modifier becomes part of the
    # ability it changes; an optional one ("you may...") is its own choice, "Water Lash + Water Whip".
    modifier_rows = reaction_modifier_rows + apply_modifiers(built, owned, mechanics, primary, pools,
                                                             automated=set(blocks["automated"]) | reaction_modifier_ids,
                                                             foundation_resource=foundation_resource, option_index=option_index)
    built.update(as_written)
    for row in built.values():
        if row["mechanic"].get("weapon_reach"):
            reach = max([5, *(int(m[1]) for weapon in weapons if (m := re.search(r"Thrown (\d+)/", weapon["properties"]))),
                         *(10 for weapon in weapons if "Reach" in weapon["properties"])])
            for way in (row, *row["variants"]):
                if way["range_ft"]:
                    way["typed"]["range_ft"] = way["range_ft"] = min(reach, way["range_ft"])
        row_numbers = row['typed']['numbers'] if row['typed'].get('source') in subpath_grants else numbers
        actions.append(_action_definition(row, actor_id, row_numbers))
        for variant in row["variants"]:
            actions.append(_action_definition(variant, actor_id, row_numbers))
        # Which augments the next use carries: a free toggle for each, and one to clear them (owner 2026-09-27, any number
        # of augments on one use; combat/zones.py augments_of).
        for augment in (row.get("loadout") or {}).get("augments") or []:
            for key, label, effect in ((augment["key"], augment["name"], {"type": "toggle_augment", "family": row["action_id"], "augment": augment["key"]}),):
                actions.append(ActionDefinition(
                    source_definition_id=f"{row['action_id']}.toggle.{hashlib.sha256(key.encode()).hexdigest()[:8]}",
                    display_name=augment_toggle_label(row["name"], label), owner_id=actor_id, economy=EconomyKind.NONE, resolution_kind="TYPED",
                    target_kind="SELF", parameters={"typed": {"effects": [effect]},
                                                    "expected_damage": 0, "player_only": True, "setting_only": True, "augment_toggle": row["action_id"], "augment_key": key,
                                                    "augment_name": label, "augment_family_name": row["name"]}))
        if row.get("loadout"):
            actions.append(ActionDefinition(
                source_definition_id=f"{row['action_id']}.toggle.none", display_name=augment_toggle_label(row["name"], None), owner_id=actor_id,
                economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                parameters={"typed": {"effects": [{"type": "toggle_augment", "family": row["action_id"], "augment": None}]},
                            "expected_damage": 0, "player_only": True, "setting_only": True, "augment_toggle": row["action_id"], "augment_key": None,
                            "augment_family_name": row["name"]}))

    # Natural weapons (e.g. Iron Fist): an attack the character always has. A "magical_strikes" row (Refined Iron
    # Fist, Heavenly Fist) makes unarmed strikes magical and may add damage types to pick from.
    magical = [row for row in blocks["passives"] if row["block"] == "magical_strikes"]
    for row in blocks["passives"]:
        if row["block"] != "natural_weapon":
            continue
        if "reach_ft" in row:  # a creature's own, as its stat block prints it
            target = creature[row["feature_id"]]["target"]
            actions.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.natural.{row['feature_id'].split('.')[-1]}", display_name=row["name"], owner_id=actor_id,
                economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=row["reach_ft"],
                parameters={"typed": {"effects": [{"type": "attack", "attack_kind": "unarmed", "count": 1, "on_hit": [{"type": "damage", "weapon_damage": True}, *row["on_hit"], *passive_on_hit("unarmed")]}],
                                      "numbers": subpath_numbers[row["feature_id"]], "weapon": row["weapon"], "duration": {"kind": "instant"}, "range_ft": None,
                                      "source": row["feature_id"], "attack_action": True},
                            **({"target_requires_state": target["requires_state"]} if target.get("requires_state") else {}),
                            "expected_damage": row["average"] + on_hit_average(passive_on_hit("unarmed"))}))
            continue
        grown = next((f"{count}d{sides}" for low, high, count, sides in row.get("dice_by_cl") or [] if low <= numbers["cl"] <= high), None)
        dice, _ = _dice(f"{grown or row.get('dice') or '1d4'} Bludgeoning")
        made = row.get("made")  # a weapon a technique makes: held while its state lasts, struck with the Cultivation Attack bonus
        if made:
            attack = {"type": "attack", "attack_kind": "weapon", "count": attacks, "on_hit": [{"type": "damage", "weapon_damage": True}, *passive_on_hit("weapon")]}
            typed = {"effects": [attack], "numbers": dict(numbers), "duration": {"kind": "instant"}, "range_ft": made.get("range_ft"), "long_range_ft": made.get("long_range_ft"),
                     "source": row["feature_id"],
                     "weapon": {"ability": "KEY", "ability_modifier": numbers["key_mod"], "damage": {"count": dice.count, "sides": dice.sides, "modifier": numbers["key_mod"]},
                                "damage_type": row["damage_types"][0], "damage_types": row["damage_types"], "properties": made["properties"],
                                "weapon_family": made["family"], "attack_delivery": "ranged" if made.get("range_ft") else "melee"}, "attack_action": True, "proficient": True}
            actions.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.made.{row['feature_id'].split('.')[-1]}", display_name=f"{row['name']} attack", owner_id=actor_id,
                economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=made.get("long_range_ft") or made["reach_ft"],
                parameters={"typed": typed, "requires_condition": f"condition:typed.state.{made['state']}",
                            "expected_damage": attacks * ((dice.count * (dice.sides + 1)) // 2 + numbers["key_mod"])}))
            continue
        ability = _attack_ability(row.get("abilities") or ["STR"], sheet=owner_sheet, owned_ids=owned_ids,
                                  mods=mods, source=row["feature_id"], kind="unarmed")
        bonus = mods.get(ability, 0)
        extra_hits = passive_on_hit("unarmed")
        types = list(row.get("damage_types") or [str(row.get("damage_type") or "BLUDGEONING")])
        types += [kind for added in magical for kind in added.get("damage_types") or [] if kind not in types]
        typed = {"effects": [{"type": "attack", "attack_kind": "unarmed", "count": attacks,
                              "on_hit": [{"type": "damage", "weapon_damage": True}, *extra_hits]}],
                 "numbers": {**numbers, "attack_bonus": pb + bonus},
                 "weapon": {"ability": ability, "ability_modifier": bonus, "damage": {"count": dice.count, "sides": dice.sides, "modifier": bonus}, "damage_type": types[0],
                            **({"damage_types": types} if len(types) > 1 else {})},
                 "duration": {"kind": "instant"}, "range_ft": None, "source": row["feature_id"], "attack_action": True}
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{short}.natural.{row['feature_id'].split('.')[-1]}", display_name=f"{row.get('name') or 'Unarmed'} attack",
            owner_id=actor_id, economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
            parameters={"typed": typed, "expected_damage": attacks * ((dice.count * (dice.sides + 1)) // 2 + bonus) + on_hit_average(extra_hits)},
        ))
        if row.get("through_after_move"):
            strike = actions[-1]
            actions.append(strike.model_copy(update={
                "source_definition_id": strike.source_definition_id + ".through", "range_ft": 10,
                "display_name": strike.display_name + " through a creature",
                "parameters": {"typed": {**typed, "through_after_move": True},
                               "expected_damage": strike.parameters["expected_damage"] // attacks}}))
        far = row.get("marked_reach")  # this strike reaches farther to the creature that bears the user's mark: a button of its own
        if far:
            from .typed_amounts import by_cl
            from .typed_executor import mark_condition_id

            strike, feet = actions[-1], by_cl(far["ft_by_cl"], numbers, 5)
            actions.append(strike.model_copy(update={
                "source_definition_id": f"{strike.source_definition_id}.marked_reach", "range_ft": feet,
                "display_name": f"{strike.display_name} (at your {far['mark']}, {feet} ft)",
                "parameters": {**strike.parameters, "typed": {**typed, "target_requires_mark": far["mark"]},
                               "target_requires_condition": mark_condition_id(far["mark"], actor_id)}}))

    # The Way of the Iron Fist's Unarmed Strike: the Iron Fist Die by Realm with the best of Strength, Dexterity and
    # Constitution. A Body Refining natural weapon keeps its own attack and takes the larger die.
    blocks["passives"].extend(lifetime.passives(owner_sheet, numbers))
    if any(row.get("block") == "opening" for row in blocks["passives"]):
        cl = int(numbers.get("cl") or 1)
        count, sides = 1, next(die for top, die in ((4, 6), (9, 8), (14, 10), (99, 12)) if cl <= top)
        ability = _attack_ability(("STR", "DEX", "CON"), sheet=owner_sheet, owned_ids=owned_ids, mods=mods,
                                  source="tianxia.aspect.iron_fist", kind="unarmed")
        natural = next((row for row in actions if ".natural." in row.source_definition_id and row.owner_id == actor_id), None)
        if natural is not None:
            weapon = (natural.parameters.get("typed") or {}).get("weapon") or {}
            damage = weapon.get("damage") or {}
            if count * (sides + 1) > int(damage.get("count") or 1) * (int(damage.get("sides") or 4) + 1):
                typed = {**natural.parameters["typed"], "weapon": {**weapon, "damage": {**damage, "count": count, "sides": sides}}}
                actions[actions.index(natural)] = natural.model_copy(update={"parameters": {**natural.parameters, "typed": typed,
                                                                                          "expected_damage": _expected_damage(typed["effects"], typed["numbers"], weapon=typed.get("weapon"), source=natural.source_definition_id)}})
        else:
            bonus = mods.get(ability, 0)
            extra_hits = passive_on_hit("unarmed")
            typed = {"effects": [{"type": "attack", "attack_kind": "unarmed", "count": attacks, "on_hit": [{"type": "damage", "weapon_damage": True}, *extra_hits]}],
                     "numbers": {**numbers, "attack_bonus": pb + bonus},
                     "weapon": {"ability": ability, "ability_modifier": bonus, "damage": {"count": count, "sides": sides, "modifier": bonus}, "damage_type": "BLUDGEONING"},
                     "duration": {"kind": "instant"}, "range_ft": None, "source": "tianxia.aspect.iron_fist", "attack_action": True}
            actions.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.natural.iron_fist_aspect", display_name="Unarmed Strike (Iron Fist)", owner_id=actor_id,
                economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                parameters={"typed": typed, "expected_damage": _expected_damage(typed["effects"], typed["numbers"], weapon=typed["weapon"])}))

    # "When you take the Attack action using Unarmed Strikes, 1 more Unarmed Strike as a Bonus Action" (Unarmed Flurry).
    # "count": how many, "focus": it expends Martial Focus.
    for row in blocks["passives"]:
        if row.get("block") != "follow_up_attack" or row["with"] != "unarmed":
            continue
        index, strike = next((i, a) for i, a in enumerate(actions) if ".natural." in a.source_definition_id and a.owner_id == actor_id)
        typed = strike.parameters["typed"]
        actions[index] = strike.model_copy(update={"parameters": {**strike.parameters, "typed": {**typed, "opens": [*typed.get("opens", []), "attacked:unarmed"]}}})
        first, *others = typed["effects"]
        one_more = {**typed, "effects": [{**first, "count": row.get("count", 1)}, *others], "attack_action": False}
        actions.append(strike.model_copy(update={
            **({"costs": (*strike.costs, ("resource:core.martial_focus", 1))} if row.get("focus") else {}),
            "source_definition_id": f"{strike.source_definition_id}#follow_up{'_focus' * bool(row.get('focus'))}", "display_name": f"{strike.display_name}: {row['name']}", "economy": EconomyKind.BONUS_ACTION,
            "parameters": {**strike.parameters, "typed": one_more, "requires_turn_flag": "attacked:unarmed",
                           "expected_damage": _expected_damage(one_more["effects"], typed["numbers"], weapon=typed["weapon"])}}))

    # Passives that grant an action of their own (owner 2026-09-28): Step Through Darkness's bonus-action teleport.
    for row in blocks["passives"]:
        if row.get("block") != "granted_action" or not isinstance(row.get("action"), dict):
            continue
        spec = row["action"]
        name = str(spec.get("name") or row.get("name") or "Granted action")
        typed = {"effects": copy.deepcopy(spec.get("effects") or []), "numbers": numbers, "duration": {"kind": "instant"},
                 "source": row["feature_id"], **({"teleport_where": spec["teleport_where"]} if spec.get("teleport_where") else {}),
                 **({"requires_inside": spec["requires_inside"]} if spec.get("requires_inside") else {})}
        base_id = f"action:typed.{short}.granted.{row['feature_id'].split('.')[-1].lower()}"
        economy = EconomyKind.BONUS_ACTION if spec.get("economy") == "bonus_action" else EconomyKind.ACTION
        actions.append(ActionDefinition(source_definition_id=base_id, display_name=name, owner_id=actor_id, economy=economy,
                                        resolution_kind="TYPED", target_kind="SELF", range_ft=None,
                                        costs=tuple((RESOURCE_IDS[pool], amount) for pool, amount in (spec.get("cost") or {}).items()),
                                        parameters={"typed": typed, "expected_damage": 0}))
        for augment in spec.get("augments") or []:
            cp = int(augment.get("cp") or 0)
            actions.append(ActionDefinition(
                source_definition_id=f"{base_id}+{str(augment.get('key') or 'augment')}", display_name=f"{name} + {augment.get('name') or 'Augment'}",
                owner_id=actor_id, economy=economy, resolution_kind="TYPED", target_kind="SELF", range_ft=None,
                costs=((RESOURCE_IDS[primary], cp),) if cp else (),
                parameters={"typed": {**typed, "effects": copy.deepcopy(augment.get("effects") or typed["effects"])}, "expected_damage": 0}))
    # Engine-built actions (owner 2026-09-28). Every builder sees the same info and the actions so far
    # (docket: wall attacks); each runs before any result is added, in their registration order.
    from .effect_cover import wall_actions
    from .carry import grip_actions
    from .turn_uses import _free_copies
    from .zones import actions as lingering_actions
    from .effect_eligibility import toggles
    from .mounts import mount_actions
    from .objects import object_actions
    from .path_numbers import compile_passives as path_passives
    from .light_sources import state_light_actions
    from .attack_reach import reach_variants
    from .ability_checks import escape_choices, movement_check_action
    from .typed_executor import state_ranges
    from .targeting import willing_non_allies

    implemented_action_ids: set[str] = set()
    from .primary_intents import declare_free
    info = {"owner_sheet": owner_sheet, "aspects": aspects, "owned_ids": owned_ids, "mechanics": mechanics,
            "passives": blocks["passives"], "numbers": numbers, "short": short, "actor_id": actor_id, "pb": pb,
            "mods": mods, "save_proficiencies": _saving_throw_proficiencies(stats),
            "primary": primary, "pools": pools, "actions": list(actions),
            "weapon_kinds": weapon_kinds, "kit": kit, "owner_items": list(owner_items or [])}
    for made in (toggles(info), wall_actions(info), grip_actions(info), _free_copies(info, generic_reactions.values()), lingering_actions(info),
                 mount_actions(info), object_actions(info), path_passives(info),
                 state_light_actions(info), reach_variants(info), movement_check_action(info), escape_choices(info),
                 state_ranges(info), willing_non_allies(info)):
        if made is None:
            continue
        actions.extend(declare_free(made))
        implemented_action_ids.update(action.source_definition_id for action in made)
    # Unmaking's Overdraw (owner 2026-09-28): a free choice, kept until changed, to Overdraw the next time an Unmaking
    # talent deals damage (once a turn; combat/unmaking.py).
    if "tianxia.aspect.unmaking" in aspects:
        for on, label in ((True, "Overdraw: ready"), (False, "Overdraw: no bonus Ruin damage (no self-damage or Black Vein Strain)")):
            actions.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.overdraw.{'on' if on else 'off'}", display_name=label, owner_id=actor_id,
                economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                parameters={"setting_only": True, "typed": {"effects": [{"type": "toggle_overdraw", "on": on}]}, "expected_damage": 0, "player_only": True}))
    # Iron Fist's Open the Gate (owner 2026-09-28): which effect an Opening brings, a free choice kept until changed.
    if any(row.get("block") == "opening" for row in blocks["passives"]):
        from .typed_executor import GATE_CHOICES, GATE_WORDS

        for choice, label in [*GATE_CHOICES.items(), *((row["feature_id"], row["name"]) for row in blocks["passives"] if row.get("instead"))]:
            actions.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.open_the_gate.{choice}", display_name=f"Open the Gate: {label}", owner_id=actor_id,
                economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                parameters={"setting_only": True, "typed": {"effects": [{"type": "open_the_gate", "choice": choice}]}, "expected_damage": 0, "player_only": True, "open_the_gate": choice,
                            "description": GATE_WORDS.get(choice) or _rules_text().get(choice, "")}))
    # Every fighter's basic options (owner 2026-09-26): the opportunity attack (catalog only, used by the reaction),
    # the 2024 unarmed Grapple/Shove, taking a dropped weapon, and improvised weapons.
    opportunity = _opportunity_attack(actions, short, actor_id, numbers, pb, mods)
    # Optional basic actions see all feature actions before the shared modifier/binding passes.
    attack_profiles = {}
    for kind in ("unarmed", "weapon"):
        hits = passive_on_hit(kind)
        attack_profiles[kind] = {"on_hit": hits, "expected_extra_damage": on_hit_average(hits)}
    from .objects import object_target_actions

    basic_info = {"actions": list(actions), "passives": blocks["passives"], "short": short, "actor_id": actor_id,
                  "owned_ids": owned_ids, "aspects": aspects,
                  "numbers": numbers, "pb": pb, "mods": mods,
                  "attack_count": attacks, "attack_profiles": attack_profiles}
    for made in (compile_basic_actions(basic_info), object_target_actions(basic_info)):
        if made is None:
            continue
        actions.extend(declare_free(made))
        implemented_action_ids.update(action.source_definition_id for action in made)
    if twin_form:
        for a in actions:
            if a.source_definition_id == f"action:typed.{short}.natural.{twin_form}":
                t = a.parameters["typed"]
                t["body_twin"] = True
                if greater_blades and pairable:
                    t.update(pair_role="lead", opens=[offhand_flag(i) for i in pairable], paired_rhythm=paired_rhythm)
                    answer = {**t, "pair_role": "answer", "opens": [], "uses": [offhand_flag("body")], "attack_action": False,
                              "effects": [{**t["effects"][0], "count": 1}], "weapon": {**t["weapon"], "omits_ability_damage": True}}
                    actions.append(a.model_copy(update={"source_definition_id": a.source_definition_id + "#offhand", "economy": EconomyKind.BONUS_ACTION,
                        "display_name": a.display_name + " Paired Strike", "parameters": {**a.parameters, "typed": answer, "requires_turn_flag": offhand_flag("body")}}))
                break
    actions.extend(_unarmed_options(opportunity, short, actor_id, pb, mods, attacks, shield=_carries_shield(kit, owner_items),
                                    pick_up=None if creature else str(_weapon_rules().get("pick_up_economy") or "BONUS_ACTION")))
    if not creature:  # a beast has no hands for them
        actions.extend(_improvised_weapon(short, actor_id, numbers, pb, mods, attacks, proficient=_improvised_proficient(owner_sheet, owned_ids), trainings=trainings))
    # What an Action ends on an adjacent creature: a Burn (also one's own), an ally's Dream Sleep.
    for name, label, ends, kind in (("extinguish", "Extinguish flames", "burning", "ALLY_OR_SELF"),
                                    ("shake_awake", "Shake awake", "dream_sleep", "ALLY")):
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{short}.{name}", display_name=label, owner_id=actor_id,
            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind=kind, range_ft=5,
            parameters={"typed": {"effects": [{"type": "remove_condition", "condition": ends, "applies_to": "target_or_self"}],
                                  "numbers": numbers, "duration": {"kind": "instant"}},
                        "expected_damage": 0, "target_requires_condition": f"condition:typed.{ends}", "basic": True}))
    # Talents that change the Unarmed Strike or its Grapple and Shove options (owner 2026-09-28: the Iron Fist Form talents
    # found nothing to change -- those actions are built here, after the other abilities' modifiers).
    actions, core_rows = _core_modifier_pass([*actions, opportunity], owned, mechanics, primary, pools, automated=set(blocks["automated"]),
                                             foundation_resource=foundation_resource, actor_id=actor_id, numbers=numbers)
    opportunity = next(a for a in actions if a.source_definition_id == opportunity.source_definition_id)
    opportunity.parameters["typed"].pop("use_modifiers", None)
    # Only the reaction uses it: neither the attack nor a version of it with a modifier is an action of one's own turn.
    actions = [a for a in actions if not (a.parameters.get("typed") or {}).get("opportunity_of")]
    paid_owners = {choice["id"]: choice["name"] for action in [*actions, opportunity]
                  for choice in (action.parameters.get("typed") or {}).get("paid_hit_choices") or []}
    blocks["passives"].extend({"feature_id": key, "name": name, "block": "paid_hit"}
                              for key, name in paid_owners.items())
    if core_rows:
        by_id = {row["id"]: row for row in core_rows}
        modifier_rows = [(by_id.pop(row["id"]) if row.get("id") in by_id and row.get("status") != "applied" else row) for row in modifier_rows]
        modifier_rows.extend(row for row in by_id.values() if row.get("status") == "applied")
    # Reach variants of the unarmed and natural attacks added since compile_actions (reach_bonus.late_reach_variants),
    # merged like the Unarmed Strike's above.
    from .attack_reach import late_reach_variants

    made = late_reach_variants({"actions": list(actions), "owned": owned, "mechanics": mechanics, "primary": primary, "pools": pools,
                                "automated": set(blocks["automated"]), "foundation_resource": foundation_resource,
                                "actor_id": actor_id, "numbers": numbers, "aspects": aspects})
    if made is not None:
        actions.extend(declare_free(made.get("actions") or []))
        implemented_action_ids.update(action.source_definition_id for action in made.get("actions") or [])
        replaced = {row["id"] for row in made.get("rows") or [] if row.get("status") == "applied"}  # its rows replace the ones that found nothing
        modifier_rows = [row for row in modifier_rows if row.get("id") not in replaced or row.get("status") == "applied"]
        modifier_rows.extend(row for row in made.get("rows") or [] if row.get("status") == "applied")
    # Talents whose own delivery is a weapon attack (owner 2026-09-27 playtest: Hewing Strike "did nothing").
    actions = _deliver_with_weapons([*actions, *_conducted(actions, weapon_kinds, owned_ids, mechanics)], weapon_kinds, mechanics, diagnostics, mods,
                                    sum(int(row.get("paid_ft") or 0) for row in blocks["passives"] if row["block"] == "weapon_training"))
    actions = _bind_unarmed_strikes(actions)
    actions = _weapon_dice(actions, weapon_kinds, mechanics)
    if any(row.get("carried_property") for row in blocks["passives"]):
        delivered = [a for a in actions if (a.parameters.get("typed") or {}).get("carries")]
        actions.extend(object_target_actions({**basic_info, "actions": delivered}) or [])
    # Areas an ability leaves on the map, and the talents that change them (owner 2026-09-27: Ashfall "had nothing
    # under it"; "we need a visual layer to show terrain effects").
    cost_of = lambda mechanic_id, action_id: _costs(mechanics[mechanic_id], primary, pb, action_id, diagnostics, pools, powering,  # noqa: E731
                                                    foundation_resource=foundation_resource)[0]
    zoning = authority.get("aspect_names") or {}, cost_of, RESOURCE_IDS.get(primary, "resource:core.qi")
    written, actions = [[row for row in actions if ((row.parameters.get("typed") or {}).get("source") in taught) is manual] for manual in (True, False)]
    actions = [*_zone_abilities(actions, mechanics, owned_ids, *zoning), *manuals.as_taught(owner_sheet, taught, written, *zoning)]
    # Summoned creatures and companions (owner 2026-09-27, combat/summons.py): the ability that calls one now summons it
    # (it used to run the creature's own statistics on the summoner -- Ghost Lantern's AC 14 as a bonus, Painted Beast's
    # Ink Fang as Ning Kai's attack), and a commanded group gets its "Command" Bonus Action.
    from . import summons as summon_rules

    creatures, summoning = summon_rules.compile_summons(owned_ids, mechanics, owner_id=actor_id, short=short, numbers=numbers, pb=pb,
                                                        cl=int(numbers.get("cl") or 1), plan=summon_plan, mods=mods,
                                                        reactions_on=(reaction_plan or AUTO)["all"],
                                                        owner_saves=saves, owner_sheet=owner_sheet)
    summon_options = summoning.pop("_options")
    from .summon_forms import compile_actions
    compile_actions(actions, owned_ids, mechanics, owner_sheet)
    creature_value = {}  # what one call brings: the whole group, or one at a time where a "limit" says how many may be out
    for record in (row["summon"] for row in creatures):
        creature_value.setdefault(record["group"], []).append(record)
    for index, row in enumerate(actions):
        typed = row.parameters.get("typed")
        source = (typed or {}).get("option_of") or (typed or {}).get("source")
        if group := ((mechanics.get(source) or {}).get("range") or {}).get("command"):
            for body in creatures:
                if body["summon"]["group"] == group:
                    typed["range_ft"] = body["summon"]["command_range_ft"]
                    actions[index] = row.model_copy(update={"range_ft": typed["range_ft"]})
        called = summoning.get((mechanics.get(source) or {}).get("form_of") or source)
        if isinstance(typed, dict) and typed.get("option_of") and typed.get("option_label"):
            # One form of a "Choose one" summon (Living Painting: Tiger, Crane ...): the source is keyed "<ability>#<form>".
            called = summoning.get(f"{typed['option_of']}#{str(typed['option_label']).lower()}") or called
        if row.resolution_kind != "TYPED" or called is None:
            continue
        arrival = {"effects": e["effects"] for e in typed.get("effects") or [] if e.get("type") == "summon" and e.get("effects")}
        typed = {**typed, "effects": [{"type": "summon", "group": called["group"], **arrival}, *(e for e in typed.get("effects") or [] if e.get("type") in ("state", "zone") or e.get("applies_to") == "self" and e.get("type") != "summon")], "area": None, "range_ft": None,
                 "duration": {**(typed.get("duration") or {"kind": "instant"}), "concentration": called["concentration"]}}
        members = creature_value.get(called["group"], [])
        group = members[0] if members else {}
        value = sum(r["expected_damage"] for r in members[:1 if group.get("limit") else group.get("commands")])
        # Opt-in printed "choose an unoccupied space you can see": reuse the
        # general CELL placement contract for any single-creature summon.
        # Missing metadata preserves the historical SELF placement catalogue.
        placement = "placement_range_ft" in called
        # Worth a few of its attacks to the AI; one with no attack (the Ghost Lantern) is left to a player, unless an effect says its ``worth``.
        actions[index] = row.model_copy(update={"target_kind": "CELL" if placement else "SELF",
                                                "range_ft": called["placement_range_ft"] if placement else None,
                                                "radius_ft": None, "concentration": called["concentration"],
                                                "parameters": {**row.parameters, "typed": typed, "summon_group": called["group"],
                                                               **({"cell_placement": {}} if placement else {}),
                                                               "expected_damage": value * 2, "needs_command": group.get("command") == "bonus_action", **({} if value or any(e.get("worth") for e in typed["effects"]) else {"inert": True})}})
    sources = [str((row.parameters.get("typed") or {}).get("source") or "") for row in actions]  # read first: two rows may share one ``typed``
    for row, source in zip(actions, sources):
        typed, part = row.parameters.get("typed"), mechanics.get(source) or {}
        if part.get("part_of"):  # its card is the whole ability's
            if typed.get("option_label"):
                typed["suboption"] = typed["option_label"]
            typed.update(option_of=part["part_of"], option_label=part["name"])
        if ((typed or {}).get("own_economy") or (part.get("activation") or {}).get("economy")) == "ritual":  # too long for a fight: chosen while setting it up (combat/prefight.py)
            row.parameters["before_fight"] = True
        if group := (typed or {}).get("once_group") or part.get("once_group"):  # "1/turn" shared by every button of one benefit
            row.parameters["blocked_by_turn_flag"] = f"typed_once_turn:{group}"
        if part.get("state"):
            if isinstance(part["state"], list) or " " in part["state"]:  # phrases of combat/event_filters.py ("marked ...")
                row.parameters["needs"] = part["state"] if isinstance(part["state"], list) else [part["state"]]
            else:
                row.parameters["requires_condition"] = "condition:typed.state." + part["state"]
            typed["source"] = part.get("form_of") or typed["source"]
        elif (part.get("activation") or {}).get("requires_state"):  # a printed "Requirement: Active X"
            row.parameters["requires_condition"] = "condition:typed.state." + part["activation"]["requires_state"]
        for flag in ("family", "fragile"):
            if value := (part.get("activation") or {}).get(flag):
                row.parameters[flag] = value
        if routes := (part.get("activation") or {}).get("routes"):
            row.parameters["routes"] = routes
        if delay := (part.get("activation") or {}).get("delay"):
            row.parameters["delay"] = delay
        for needs in ("needs", "needs_target"):  # states of combat/event_filters.py
            if state := (typed or {}).get(needs) or (part.get("activation") or {}).get(needs):
                row.parameters[needs] = state
        if needs := (part.get("way_needs") or {}).get(row.source_definition_id.rpartition("#pay")[2]):  # one way to pay it only works on some targets
            row.parameters["needs_target"] = needs
        if typed and (unless := typed.get("unless_state") or part.get("unless_state")):
            if " " in unless or "|" in unless:
                row.parameters["needs"] = [*(row.parameters.get("needs") or []), *("not " + state for state in unless.split("|"))]
            else:
                row.parameters["requires_absent_condition"] = "condition:typed.state." + unless
        # Owner 2026-09-26 (step 11): an ability combat runs nothing for (Talisman Recall's bare save, Qi Sensing's
        # text) is kept off the AI's menu (combat/gate4_context.py); a player still sees and can use it.
        typed = row.parameters.get("typed")
        if row.resolution_kind == "TYPED" and isinstance(typed, dict) and typed.get("weapon") is None and not _does_something(typed.get("effects"), source=row.source_definition_id) \
                and not typed.get("zone_spec"):  # an area left on the map does something (owner 2026-09-27)
            row.parameters["inert"] = True
            # Its text for the log when it is used: the GM
            # resolves it, and the table shows that the use happened.
            # General display seam for every manual ability: complete builder
            # prose, not the shortened source excerpt used for classification.
            # Keep _gm_text's build-choice use below on the original rules.
            from .display_text import plain as player_prose
            typed["gm_text"] = player_prose(_rules_text().get(str(typed.get("option_of") or typed.get("source") or "")))
        elif row.resolution_kind == "TYPED" and isinstance(typed, dict) and (rows := typed.get("effects")) and all(
                e.get("type") == "save" and e.get("applies_to") == "self" and not e.get("on_success") for e in rows):
            row.parameters["inert"] = True  # it can only hurt whoever presses it: off the computer's menu, the player's to press
        if isinstance(typed, dict):  # its targets must hear the user (Deafened, 2024); its shots ignore Half Cover
            record = mechanics.get(str(typed.get("option_of") or typed.get("source") or "")) or {}
            if words := (part.get("activation") or {}).get("announcement"):
                typed["announcement"] = words
            typed.update({flag: record[flag] for flag in ("half_cover_materials", "requires_hearing", "voiceless", "ignores_half_cover", "ignores_cover", "through_solid") if record.get(flag)})
    # A command follows its own rule, not the timing of the rite that called the creature.
    for command in summon_rules.owner_actions(creatures, owner_id=actor_id, short=short, numbers=numbers):
        actions.append(command if command.parameters["expected_damage"] else
                       command.model_copy(update={"parameters": {**command.parameters, "inert": True}}))
    carrying = _carrying(identity, kit, owner_items or [], scores.get("STR", 10), armor_choice_ac, mods,
                         armour.carried_note(armor_choice_ac, kit, mods), worn_treasures=tuple(attuning["worn"]), metal_weight=equipment.metal_weight)
    for trait in blocks["passives"]:
        if trait.get("kind") == "carrying_capacity":
            carrying["capacity_lb"] *= trait["times"]
            carrying["over"] = float(carrying["weight_lb"]) > carrying["capacity_lb"]
    carrying["attunement"] = {"used": attuning["used"], "max": attuning["max"], "attuned": attuning["attuned"]}
    for item in carrying["items"]:
        if item.get("attunement_slots"):
            item["attuned"] = item["key"] in attuning["attuned"]
    if attuning["live"]:
        silent = [item["key"] for item in carrying["items"] if item.get("attuned") is False]
        blocks["passives"].insert(0, dict(block="on_event", event="initiative", by="self", feature_id="attunement", name="Attunement",
            effects=[dict(type="state", name="attunement", applies_to="self", duration="until_removed", rule={"items_suppressed": silent})]))
    speed_ft = int((_json(stats.get("speed")) or {}).get("walking_ft") or 30)
    # 2024: falling short of the worn armour's Strength requirement costs 10 feet of Speed, not AC.  It is a property of
    # what the character wears, so it is in the compiled bundle the sheet and the fight both read.  Armour carried
    # rather than worn asks for no Strength at all.
    strength_penalty = armour.speed_penalty_ft(kit, scores.get("STR", 10), armor_choice_ac, mods)
    if strength_penalty:
        speed_ft = max(0, speed_ft - strength_penalty)
        diagnostics.append(f"Armour needs more Strength than this character has: Speed -{strength_penalty} ft")
    carrying["speed_ft"] = speed_ft  # unburdened; the template below is 5 when over capacity (combat/carry.py corrects it in a fight)
    by_id = {row.source_definition_id: row for row in actions}
    for item in carrying["items"]:
        # Items in a fight: Drop is free (2024); a dropped weapon is disarmed until picked up again
        # (its own Pick up), anything else has its own Pick up. The location ledger gates these actions at runtime.
        attack = next((entry["owner_action"] for entry in own_weapon_actions
                       if entry["row"]["inventory_key"] == item["key"]
                       and by_id[entry["owner_action"]].parameters["typed"].get("inventory_key") == item["key"]), None)
        if attack is None:
            suffix = item["item_id"].split(".")[-1]
            attack = f"action:typed.{short}.weapon.{suffix}" + (".treasure" if item["key"] == "treasure_weapon" else "")
        if attack in by_id:
            item["weapon_action"] = attack
        key = hashlib.sha256(item["key"].encode("utf-8")).hexdigest()[:10]
        effect = {"type": "drop_item", "item": item["key"]}
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{short}.item_drop.{key}", display_name=f"Drop {item['name']}", owner_id=actor_id,
            economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
            parameters={"typed": {"effects": [effect], "numbers": numbers, "duration": {"kind": "instant"}},
                        "expected_damage": 0, "item_action": "drop", "item_key": item["key"], "free_primary": True},
        ))
        if not item.get("weapon_action"):
            actions.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.item_pickup.{key}", display_name=f"Pick up {item['name']}", owner_id=actor_id,
                economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                parameters={"typed": {"effects": [{"type": "pickup_item", "item": item["key"]}], "numbers": numbers,
                                      "duration": {"kind": "instant"}},
                            "expected_damage": 0, "item_action": "pickup", "item_key": item["key"], "free_primary": True},
            ))
    # The Hide and Search actions (combat/stealth.py).
    stealth_bonus = check_bonus("Stealth")
    perception_bonus = check_bonus("Perception")
    for key, name, effect in (
        ("hide", "Hide", {"type": "hide", "bonus": stealth_bonus, **({"mode": "DISADVANTAGE"} if carrying.get("stealth_disadvantage") else {})}),
        ("search", "Search", {"type": "search", "bonus": perception_bonus}),
    ):
        actions.append(ActionDefinition(
            source_definition_id=f"action:typed.{short}.{key}", display_name=name, owner_id=actor_id, economy=EconomyKind.ACTION,
            resolution_kind="TYPED", target_kind="SELF",
            parameters={"typed": {"effects": [effect], "numbers": numbers, "duration": {"kind": "instant"}},
                        "expected_damage": 0, **({"player_only": True} if key == "hide" else {}), "stealth": key, "basic": True}))
    for action in actions:  # an ability that begins with the Hide action is offered where that action is
        first = next(iter((action.parameters.get("typed") or {}).get("effects") or ()), {})
        if first.get("type") == "basic_action" and first["action"] == "hide":
            action.parameters.update(stealth="hide", hide_inside=first.get("inside"))
    # Same immutable action-transform contract used by the newer rider lanes: each pure
    # transform sees the previous one's replacement; None keeps the current action.
    from .equipment_properties import compile_ammunition
    from .area_safety import aim_at_any_square
    from .ability_checks import seal_escape_choices
    from .object_interaction import inspection_target
    from .alternative_payments import option_payment
    from .recipient_choices import chosen_area_scale, weapon_roster_action
    from .save_adjustments import carry_save_trigger_rider
    from .granted_movement import declare_hazard_permission
    from .targeting import mark_target_contract
    for index, action in enumerate(actions):
        action_info = {"owner_sheet": owner_sheet, "owned_ids": owned_ids,
                       "numbers": numbers, "mods": mods, "pb": pb, "carrying": carrying, "mechanics": mechanics,
                       "passives": blocks["passives"]}
        if (changed := aspect_profile(action, action_info)) is not None:
            action = changed
        if (changed := compile_ammunition(action, action_info)) is not None:
            action = changed
        if (changed := aim_at_any_square(action, action_info)) is not None:
            action = changed
        if (changed := aspect_numbers(action, action_info)) is not None:
            action = changed
        if (changed := label_riders(action, action_info)) is not None:
            action = changed
        if (changed := seal_escape_choices(action, action_info)) is not None:
            action = changed
        if (changed := inspection_target(action, action_info)) is not None:
            action = changed
        if (changed := option_payment(action, action_info)) is not None:
            action = changed
        if (changed := chosen_area_scale(action, action_info)) is not None:
            action = changed
        if (changed := weapon_roster_action(action, action_info)) is not None:
            action = changed
        if (changed := carry_save_trigger_rider(action, action_info)) is not None:
            action = changed
        if (changed := capture(action, action_info)) is not None:
            action = changed
        if (changed := declare_hazard_permission(action, action_info)) is not None:
            action = changed
        if (changed := mark_target_contract(action, action_info)) is not None:
            action = changed
        actions[index] = action
    from .critical_attacks import settings as attack_modifier_settings
    actions = attack_modifier_settings(actions)
    # Only the declaration price can be discounted here. Riders are paid separately on a hit.
    exchanges = (p for p in blocks["passives"] if p.get("kind") == "exchange_cost" and own_pool)
    for trade in exchanges:
        from .event_filters import in_pool_scope
        from .action_variants import extend_variant, choice as payment_choice
        stock = next(p for p in blocks["passives"] if p["block"] == "generate" and p["resource_id"] == own_pool["resource_id"])
        key = trade["feature_id"]
        for base in list(actions):
            typed = base.parameters.get("typed") or {}
            if not in_pool_scope(stock["scope"], typed):
                continue
            if not any(pool == trade["pool"] and due > trade["minimum"] for pool, due in base.costs):
                continue
            price = [(pool, max(trade["minimum"], due - trade["amount"]) if pool == trade["pool"] else due)
                     for pool, due in base.costs] + [(stock["resource_id"], 1)]
            option = payment_choice("payment", key, mechanics[key]["name"], cost_delta(price, base.costs))
            alternate = extend_variant(base, option)
            actions.append(alternate.model_copy(update={"source_definition_id": base.source_definition_id + "+" + key,
                                                         "costs": tuple(price), "display_name": base.display_name + " + " + option.label}))
            if cure := trade.get("cure"):
                price = [*base.costs, (stock["resource_id"], 1)]
                option = payment_choice("payment", key + ".cure", mechanics[key]["name"] + " — end " + cure.title(), cost_delta(price, base.costs))
                alternate = extend_variant(base, option)
                heal = {"type": "end_effect", "applies_to": "self", "conditions": [cure], "select": "any", "count": "all"}
                params = {**alternate.parameters, "needs": [*base.parameters.get("needs", ()), cure],
                          "typed": {**typed, "on_payment": [heal]}}
                actions.append(alternate.model_copy(update={"source_definition_id": base.source_definition_id + "+" + key + ".cure",
                    "parameters": params, "costs": tuple(price), "display_name": base.display_name + " + " + option.label}))
    from .action_publication import has_resolution
    publication_info = {"owner_sheet": owner_sheet, "owned_ids": owned_ids, "mechanics": mechanics,
                        "actor_id": actor_id, "implemented_action_ids": implemented_action_ids}
    publication_statuses = feature_status()
    actions = [action for action in actions if has_resolution(action, publication_statuses, publication_info)]
    offered_ids = {action.source_definition_id for action in actions}  # the augment switches of an ability go with its button
    actions = [action for action in actions if action.parameters.get("augment_toggle", action.source_definition_id) in offered_ids]
    if roster:
        from . import tempers
        living_sources.buttons(actions, mechanics, roster, info, resources)
    furnace.buttons(actions, resources, blocks["passives"], owner_items or [], owner_sheet, actor_id, numbers, primary, mechanics)
    if div := owner_sheet.get("divinity"):
        from .divinity import gate_actions, gift_actions, has_gates
        actions += gift_actions(actor_id, div)
        if div["gifts"] and has_gates(div, resources):
            actions += gate_actions(actor_id)
    actions.sort(key=lambda row: row.source_definition_id)
    if carrying["over"]:
        # 2024 Carrying Capacity (owner 2026-09-26, "we should probably do that as well"): past it, Speed is at most 5 feet.
        speed_ft = min(speed_ft, 5)
        diagnostics.append(f"Carrying {carrying['weight_lb']} lb, over the {carrying['capacity_lb']} lb capacity: Speed 5 ft")
    carrying["template_speed_ft"] = speed_ft
    # A limited modifier's variant (apply_modifiers here, in the core pass, or in a plug-in) spends its counter far from
    # where _costs declares the others: every use counter an action spends exists, once.
    declared = {row.resource_id for row in resources}
    for action in actions:
        typed = action.parameters.get('typed')
        record = mechanics.get((typed or {}).get('source'), {})
        target = record.get('target')
        # Reviewed rows support both a plain target phrase and a structured one.
        target_text = str((target.get('text') if isinstance(target, dict) else target) or '')
        if typed is not None and 'you can see' in ' '.join(target_text.lower().split()):
            typed['requires_seen_target'] = True
        if typed is not None and isinstance(target, dict) and target.get('unseen_exception'):
            typed['target'] = target
        for resource_id, _amount in action.costs:
            if resource_id.startswith("resource:uses.") and resource_id not in declared:
                declared.add(resource_id)
                limit = str(mechanics.get(resource_id[len("resource:uses."):], {}).get("use_limit") or "").lower().removeprefix("text:")
                resources.append(_use_counter(resource_id, pb if limit.startswith("pb times") else 1))
    resources = per_target_counters(resources, mechanics)  # "once per creature per rest": the limit is kept per creature
    from .dynamic_size import category_name
    armor_terms: list[dict[str, Any]] = []
    equipment_magic: dict[str, int] = {}
    # General equipment-bonus policy: quote once so AC and its passive receipt agree.
    from .armour import training_bonus
    shield_ac = armour.shield_ac_bonus(kit, owner_items)
    trained_shield_ac = training_bonus(shield_ac,
        {'owner_sheet': owner_sheet, 'owned_ids': owned_ids, 'kit': kit, 'owner_items': owner_items})
    if trained_shield_ac is not None:
        shield_ac = trained_shield_ac
    if type(shield_ac) is not int or shield_ac < 0:
        raise ValueError('compile_shield_bonus requires a nonnegative integer')
    # Cones never get an "include the cone's starting space" alternative: every cone starts on its user, so that
    # choice only meant hitting yourself.
    # Final composition: providers see native and engine-built actions,
    # after target variants, before action IDs and the bundle hash are sealed.
    # special_attacks (priority 0) runs before pre_roll_attack (priority 1000), which folds last.
    from .action_variants import rest_of_the_attack_action
    compose_info = {"owner_sheet": owner_sheet, "owned_ids": owned_ids,
                    "aspects": aspects, "passives": blocks["passives"], "actor_id": actor_id,
                    "actions": list(actions)}
    for made in (rest_of_the_attack_action(compose_info), fold_pre_roll_attack_modifiers(compose_info)):
        if made is not None:
            actions.extend(declare_free(made))
    # A row carries a family identity only when the family really exists: a plug-in clone of a compiled
    # action is its own separately named action, not a second "Standard" choice of the source action.
    from .action_variants import settle_families
    actions = settle_families(actions)
    hp_maximum = _require_maximum_hp(stats)
    hp_bonus = hp_maximum - _require_maximum_hp(base_sheet["ability_scores_and_statistics"]) if enhanced else 0
    initial_hp = (_json(stats.get("hit_points")) or {}).get("build_state_current") if hp_bonus else None
    initiative = _json(stats.get("initiative")) or {}
    template = ActorTemplate(
        entity_id=actor_id, display_name=str(identity.get("name") or identity.get("display_name") or "Factory character"),
        creature_types=printed_creature_types(identity),
        team_id="team:factory", primary_combatant=True,
        # Dual Wielding's Twin-Weapon Training, Balanced Defense: +1 AC (+2 at CL 10) with a pair of one-handed melee weapons, no shield.
        armor_class=armour.armor_class(base_ac, kit, mods, diagnostics=diagnostics, owner_items=owner_items,
                                      always_on=always_on_ac, choice_ac=armor_choice_ac, calculations=alternate_ac, breakdown=armor_terms, shield_override=shield_ac, magic_bonuses=equipment_magic) + ((2 if int(numbers.get("cl") or 1) >= 10 else 1) if "TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING" in ids
                                                                   and _qualifying_pair(weapons[:own_count], pairable, mixed, int(body_twin_ok)) and not _carries_shield(kit, owner_items) else 0),
        maximum_hp=maximum_hp(trades, hp_maximum, int(numbers["cl"])), speed_ft=speed_ft,
        initial_hp=initial_hp if initial_hp != hp_maximum else None,
        # Independent source-sheet movement facts survive native build/import.
        **{mode + '_speed_ft': (_json(stats.get('speed')) or {}).get(key, 0)
           for mode, key in (('fly', 'flying_ft'), ('climb', 'climbing_ft'),
                             ('swim', 'swimming_ft'), ('burrow', 'burrowing_ft'))},
        hover=bool((_json(stats.get('speed')) or {}).get('hover')),
        initiative_bonus=published_total(initiative.get("bonus"), default=mods.get(initiative_ability(initiative), 0))
                         + (tempers.initiative(roster["stock"]) if roster else 0),
        dexterity_score=scores.get("DEX", 10), proficiency_bonus=pb,
        strength_score=scores.get("STR", 10),
        size_category=category_name(identity.get("size")),
        saving_throws=saves,
        resources=tuple(resources), action_ids=tuple(row.source_definition_id for row in actions if not row.parameters.get("before_fight")), reaction_ids=(),
    )
    template = furnace.body(template, owner_items or [])
    for row in creatures:
        if row["summon"].get("owner_ac"):
            row["actor_template"]["armor_class"] = template.armor_class
    # Complete trigger providers own payment and delivery; generic markers must
    # not compete with them (including for characters without native Subpaths).
    claimed_triggers = {row["feature_id"] for row in blocks["passives"]
                        if isinstance(row.get("trigger_owner"), str) and row["trigger_owner"]}
    unclaimed_reactions = [row for row in generic_reactions.values() if row["feature_id"] not in claimed_triggers]
    paid_events = [row for row in blocks["passives"] if row["block"] == "on_event" and row.get("optional")]
    reaction_rows = [*paid_events, *blocks["reactions"], *unclaimed_reactions,
                     {"feature_id": "opportunity_attack", "name": "Opportunity Attack", "block": "opportunity",
                      "resource_id": "", "action_id": opportunity.source_definition_id,
                      **({"made": made_weapons} if (made_weapons := [row.source_definition_id for row in actions if ".made." in row.source_definition_id]) else {}),
                      "reach_ft": int(opportunity.range_ft or 5)}]
    _event_zones([*reaction_rows, *blocks["passives"]], mechanics, authority.get("aspect_names") or {}, numbers)
    reactions = [*_alternative_payments(reaction_rows, mechanics), *reaction_rows]
    blocks["passives"] = mark([*(row for row in blocks["passives"] if row not in paid_events),
                               *(row for row in reactions if row["block"] == "on_event")], reaction_plan or AUTO)
    reactions = mark([row for row in reactions if row["block"] != "on_event"], reaction_plan or AUTO)
    # Value the delivered effects after weapon binding, variants and extension
    # transforms. Saved bundles are deserialized by register_bundle unchanged;
    # this hint is published only when a character is freshly compiled.
    actions = [_with_rider_utility(action) for action in actions]
    opportunity = _with_rider_utility(opportunity)
    # An unarmed attack is nonmagical damage unless the character's strikes are magical; the packet says which
    # before it is sealed.
    actions = _classify_unarmed_attacks(actions, mundane=not magical)
    opportunity = _classify_unarmed_attacks([opportunity], mundane=not magical)[0]

    # How far the fight table actually got with each Insight this character owns.
    # Names, not ids: the sheet library shows these to a player.
    _insight_applied: dict[str, list[str]] = {}
    for row in [*blocks["passives"], *reactions]:
        feature_id = row.get("feature_id")
        if isinstance(feature_id, str) and feature_id.startswith("insight.") and feature_id in insight_boundaries:
            _insight_applied.setdefault(feature_id, []).append(
                _insight_grant_label(row, str(insight_boundaries[feature_id]["name"])))
    for row in actions:
        source = str(((row.parameters or {}).get("typed") or {}).get("source") or "")
        owner = next((key for key in insight_boundaries if source == key or source.startswith(key + "#")), "")
        if owner:
            _insight_applied.setdefault(owner, []).append(_insight_action_label(row))
    for row in modifier_rows:
        feature_id = str(row.get("id") or "")
        if feature_id.startswith("insight.") and feature_id in insight_boundaries and row.get("status") == "applied":
            _insight_applied.setdefault(feature_id, []).append(_insight_modifier_label(
                row, str(insight_boundaries[feature_id]["name"]),
                (mechanics.get(feature_id) or {}).get("modifier")))
    insights = _insight_boundaries(insight_boundaries, _insight_applied)
    skill_ranks = {name: row.rank for name, row in listed_skills.items() if row.rank is not None}
    contest = {}
    if levels := owner_sheet.get("identity", {}).get("path_levels"):
        highest = max(levels.values())
        contest["highest_path_mod"] = max(mods[path_keys.sheet_key(owner_sheet, path)] for path, cl in levels.items() if cl == highest)
    bundle = {
        "schema": SCHEMA,
        "actor_id": actor_id,
        "typed_authority_sha256": rule_sha256(TYPED_AUTHORITY),
        "actor_template": template.model_dump(mode="json"),
        **({"equipment_hp_bonus": hp_bonus} if hp_bonus else {}),
        "actor_numbers": {**numbers, **contest, "ability_mods": mods},
        **({"effective_ability_scores": scores} if enhanced else {}),
        # Numeric provenance is separate from totals and presentation strings.
        **({"equipment_magic": equipment_magic} if equipment_magic else {}),
        # Optional display provenance; register_bundle and saved fights ignore it.
        "armor_terms": armor_terms + ([{"source": "other compiled standing bonuses", "value": template.armor_class - sum(row["value"] for row in armor_terms)}]
                                       if template.armor_class != sum(row["value"] for row in armor_terms) else []),
        # The opportunity attack is in the catalog but not among the actor's actions: only the reaction uses it.
        "action_catalog": [row.model_dump(mode="json", exclude_none=True) for row in [*actions, opportunity]],
        # "insights" is present only for a character that owns one, so a fight without
        # an Insight keeps the byte-identical diagnostics it had before.
        "diagnostics": {"skipped": _sorted_skipped(skipped, actions, owned_ids, mechanics, carrying["items"]), "notes": diagnostics,
                        **({"insights": insights} if insights else {})},
        "carrying": carrying,
        **({"save_proficiencies": saves_} if (saves_ := _saving_throw_proficiencies(stats)) else {}),
        # Generic roll provenance: explicit sheet/compiled Expertise ranks only.
        # Absent ranks remain unknown; consumers must not guess from skill bonuses.
        **({"skill_proficiency": skill_ranks} if skill_ranks else {}),
        # The table and fight read the same listed check totals, regardless of sheet storage type.
        **({"skills": skills} if skills else {}),
        # Its senses (docket 2026-09-28, combat/senses.py): Darkvision, Blindsight, Tremorsense, Truesight and the Aspects'
        # own (Bloodsense, Qi Sensing, Spiritual Sense), from the records it owns (combat/rules/senses.json).
        **({"senses": senses_} if (senses_ := _senses.compile_grants(owned_ids, int(numbers.get("cl") or 1), [*(owner_sheet.get("senses") or []),
                *({"feature_id": mid, **mechanics[mid]["sense"]} for mid in owned_ids if mechanics.get(mid, {}).get("sense"))])) else {}),
        "modifiers": [{**row, "status": "applied", "applied": row.get("applied") or ["the weapon pairing"]}
                      if row.get("id") in HANDLED_IN_CODE and row.get("status") != "applied" else row for row in modifier_rows],
        "typed_reactions": reactions,
        "reaction_plan": shown_plan([*reactions, *blocks["passives"]], reaction_plan or AUTO, mechanics),
        # Its summoned creatures and companions, each a fighter of its own (combat/summons.py).
        "summons": creatures,
        "summon_options": summon_options,
        # "You can maintain a number of Rising Marks equal to your Proficiency Bonus" (step 8, owner 2026-09-26): each
        # capped mark's limit, enforced by typed_executor.block_mark (the oldest one ends).
        # A carried shield is a fact about the fighter (its +2 AC is inside the AC number): "cannot benefit from Shield AC" needs it
        # (combat/ext/guard_broken.py).
        "typed_passives": [*blocks["passives"], *([{"feature_id": "shield_ac", "block": "shield_ac", "amount": shield_ac}] if _carries_shield(kit, owner_items) else []),
                           {"feature_id": "mark_caps", "block": "mark_caps", "caps": {
            str(row["name"]).lower(): (pb if str(row.get("max")).lower() == "pb" else int(row["max"]))
            for row in typed_resources.values()
            if row.get("kind") == "mark" and str(row.get("max") or "none").lower() not in ("none", "") and (str(row.get("max")).lower() == "pb" or str(row.get("max")).isdigit())}}],
        # Its own weapons, for the other fighters in a fight to compile as weapons they might take (held_weapons).
        "weapons": own_weapon_actions,
        # Which Path pool pays each choosable ability (owner 2026-09-25, Q19); empty "choices" for a
        # single-Path character, since there is nothing to choose.
        "powering": {"pools": [name.capitalize() for name in pools],
                    "choices": {action_id: {"name": name, "pool": pool.capitalize()} for action_id, name, pool in choosable}},
    }
    # Buffs it may have cast before a fight (owner 2026-09-29, combat/prefight.py): the options, and none picked; a fight
    # made by the combat service picks them (the player's, or the AI's best two).
    from . import prefight

    bundle["prefight"] = {"options": prefight.options(actions, actor_id),
                          "picks": [], "chosen": False}
    # Its Cultivation Level also supplies the explicitly configured legacy concentration ceiling.
    bundle["cl"] = int(numbers.get("cl") or 1)
    # Seal the general concentration capacity contract alongside this character;
    # subsequent rules edits must not change old saved fights' admission/replay.
    from . import concentration

    bundle["texts"] = {key: art["text"] for key, art in arts.items()}  # what the abilities its owner made say of themselves
    bundle["texts"].update(dao.texts)
    bundle["texts"].update({key: row["text"] for key, row in body_powers.items()})
    bundle["realm_gifts"] = dao.shown(realm_gifts.values())
    bundle["core_powers"] = [{"record_id": key, "display_name": row["name"], "full_description": row["text"]} for key, row in creature.items()] if core else []
    bundle["concentration_rules"] = {"capacity": str(concentration.rules().get("capacity") or "cultivation_level"),
                                     "limits_by_cl": copy.deepcopy(concentration.rules().get("limits_by_cl") or [[1, 1]])}
    if linked := owner_sheet.get("linked_concentration"):
        bundle["concentration_rules"]["linked"] = linked
    # Each of these keeps the bundle when it answers None.
    from .carry import starting_equipment
    from .item_uses import seal_properties
    from .armour import utilize_actions as shield_utilize_actions
    bundle_info = {
        "owner_sheet": owner_sheet, "kit": kit, "owner_items": list(owner_items or []),
        "numbers": numbers, "actor_id": actor_id, "primary": primary, "mechanics": mechanics,
        "owned_ids": owned_ids, "mods": mods}
    if (sealed := starting_equipment(bundle, bundle_info)) is not None:
        bundle = sealed
    if (sealed := seal_properties(bundle, bundle_info)) is not None:
        bundle = sealed
    if (sealed := shield_utilize_actions(bundle, bundle_info)) is not None:
        bundle = sealed
    from .formation_gates import equip
    equip(bundle, owner_items or (), owner_sheet or {})
    if div := owner_sheet.get("divinity"):
        bundle["divinity"] = div
        if div["hollow"] and not div["native"]:
            bundle["cl"] = bundle["actor_numbers"]["cl"] = 1
            for action in bundle["action_catalog"]:
                if numbers := action["parameters"].get("typed", {}).get("numbers"):
                    numbers["cl"] = 1
    return bundle


def _fits(weapon: dict[str, Any], delivery: dict[str, Any]) -> bool:
    """A delivery with ``properties`` needs any one of them, e.g. ["Light", "Finesse"]."""
    from weapon_requirements import fits_delivery_kind, fits_delivery_family, source_weapon_family

    if delivery.get("properties") and not any(_has_property(weapon["properties"], name) for name in delivery["properties"]):
        return False
    if not fits_delivery_kind(weapon, delivery):
        return False
    family = delivery.get("family")
    if not family:
        return True
    # Source-defined families are not proficiency-name substrings. The Greatbow
    # family reads the authoritative item (weapon_requirements.source_families),
    # never the possibly renamed action label.
    if family == 'greatbow':
        from factory_authoring.starting_kits import item_definition
        return source_weapon_family(item_definition(str(weapon.get("item_id") or ""))) == family
    return fits_delivery_family(weapon, delivery)


def _pair_in_state(passives: list[dict[str, Any]], weapons: list[dict[str, Any]], pairable: list[int], index: int, dice: DiceSpec) -> list[dict[str, Any]]:
    """What a weapon of a pair deals while its owner is in a state (block "pair_weapons", "while"): the higher die and any damage
    type of the pair ("shared"), or its ability modifier on every Paired Strike too ("ability")."""
    out = []
    for row in passives if index in pairable and len(pairable) > 1 else ():
        if row["block"] != "pair_weapons":
            continue
        pair = [(_dice(str(weapons[other]["damage"])), _weapon_damage_types(str(weapons[other]["damage"]))) for other in pairable] if row.get("shared") else []
        best = max([dice, *(die for (die, _kind), _types in pair)], key=lambda die: die.count * (die.sides + 1))
        out.append({"name": row["while"], "ability": row.get("ability"), "damage": {"count": best.count, "sides": best.sides},
                    **({"damage_types": list(dict.fromkeys(kind for _die, types in pair for kind in types))} if pair else {})})
    return out


_LEAVES_THE_TARGET = {"zone", "summon", "teleport", "terrain", "aura", "origin_choice", "move_typed_area"}  # an area, a creature, a place or a separate thing


def _conducted(actions: list[ActionDefinition], weapon_kinds: list[dict[str, Any]], owned_ids: list[str], mechanics: dict[str, Any]) -> list[ActionDefinition]:
    """Techniques carried by one attack of a weapon, or of the floating Domain Armament: one more way to use each Qi-powered technique
    aimed at a single creature. An owned record's ``conducts`` rows say with what: ``family`` (and ``kind``) of weapon, ``qi`` more it
    costs, ``before`` (effects that come first: where the shot starts), ``within_ft`` the farthest technique it takes, ``longer`` (the longer of the two ranges counts), ``needs`` (a state of its user), ``called`` (the weapon's name on the button)
    and ``ability`` (the attack's own, for a weapon that may use another; "key": the user's Qi Cultivation key ability; a row with
    nothing but that gives it to all the others); ``volley`` ("pb"): on the Attack action it may ride up to that many of the weapon's attacks,
    1 Qi for each after the first, what it does for its user still once. A miss delivers nothing;
    a hit deals the weapon's damage, then does all the technique does."""
    from .action_variants import extend_variant

    rows = [row for key in owned_ids for row in (mechanics.get(key) or {}).get("conducts") or []]
    all_of_them = {key: value for row in rows if not row.get("family") for key, value in row.items()}
    rows = [{**row, **all_of_them} for row in rows if row.get("family")]
    floating = next((row for row in actions if row.source_definition_id.endswith("domain_armament#assault")), None) if rows else None
    floating_state = "armament_assault"
    out = []
    for base in actions if rows else ():
        typed = base.parameters.get("typed") or {}
        effects = [effect for effect in typed.get("effects") or [] if isinstance(effect, dict)]
        strikes = [effect for effect in effects if effect.get("type") == "attack"]
        qi = any(pool == RESOURCE_IDS["qi"] and amount > 0 for pool, amount in base.costs) or str(typed.get("source") or "").startswith(path_keys.QI_SOURCES)
        if not qi or base.target_kind != "HOSTILE_ENTITY" or base.economy not in (EconomyKind.ACTION, EconomyKind.BONUS_ACTION) or typed.get("weapon") or typed.get("augments") \
                or (typed.get("area") or {}).get("size_ft") or typed.get("targets") or any(effect["type"] in _LEAVES_THE_TARGET for effect in _walk(effects) if effect.get("type")) \
                or any(int(effect.get("count") or 1) > 1 or effect.get("strike_with") or effect.get("attack_kind") in ("weapon", "unarmed") for effect in strikes):
            continue
        carried = [*(part for effect in effects for part in (effect.get("on_hit") or [] if effect in strikes else [effect])), {"type": "delivered"}]
        for row in rows:
            if row.get("within_ft") and int(base.range_ft or 5) > row["within_ft"]:
                continue
            costs = tuple((pool, amount) for pool, amount in dict([*base.costs, (RESOURCE_IDS["qi"], dict(base.costs).get(RESOURCE_IDS["qi"], 0) + int(row.get("qi", 1)))]).items() if amount)
            for way in ("weapon", "armament") if floating is not None and not row.get("no_armament") else ("weapon",):
                name = "Domain Armament" if way == "armament" else ("thrown " if row.get("kind") == "thrown" else "") + (row.get("called") or row["family"])
                own = {key: value for key, value in typed.items() if key != "loadout"}
                if way == "armament":
                    swing = floating.parameters["typed"]
                    own.update(effects=[{**effect, "on_hit": [*effect["on_hit"], *carried]} if effect["type"] == "attack" else effect
                                                                 for effect in copy.deepcopy(swing["effects"])], carries=len(carried) - 1, carried_by="armament")
                else:
                    own.update(effects=[*copy.deepcopy(row.get("before") or []), {"type": "attack", "attack_kind": "weapon", "count": 1, "on_hit": carried}], carries=len(carried) - 1, carried_by=row["family"],
                               weapon_delivery={key: row.get(key) for key in ("family", "kind", "ability", "volley")} | ({"longer": base.range_ft} if row.get("longer") else {}))
                parameters = {key: value for key, value in base.parameters.items() if key != "augment_loadout"} | {"typed": own}
                needs = [row["needs"]] if row.get("needs") and not (way == "armament" and row["needs"].startswith("moved ")) else []  # the Armament goes to its target itself
                if needs or way == "armament":  # states of its user (combat/event_filters.py)
                    own["needs"] = [*(typed.get("needs") or []), *needs, *([floating_state] if way == "armament" else [])]
                key = f"conducted_{name.lower().replace(' ', '_')}"
                action = base.model_copy(update={"source_definition_id": f"{base.source_definition_id}#{key}", "display_name": f"{base.display_name} (through your {name})",
                                                 "variant": base.variant or variant(base.source_definition_id, base.display_name), "costs": costs, "parameters": parameters,
                                                 **({"range_ft": floating.range_ft} if way == "armament" else {})})
                if all(action.source_definition_id != other.source_definition_id for other in out):
                    out.append(extend_variant(action, choice("through", key, f"Through your {name}", cost_delta(costs, base.costs))))
    return out


def _deliver_with_weapons(actions: list[ActionDefinition], weapon_kinds: list[dict[str, Any]], mechanics: dict[str, Any],
                          diagnostics: list[str], mods: dict[str, int], paid_ft: int = 0) -> list[ActionDefinition]:
    """A talent whose own delivery is a weapon attack ("Make a melee weapon attack with an axe weapon. On a hit, the
    attack deals its normal weapon damage") attacks with the
    character's best fitting weapon: that weapon's attack bonus, damage, enchantments, mastery and reach, plus the
    talent's own on-hit effects. A Special Attack ("Parent Action: Attack") is one more way to make that weapon's
    Attack action: every attack of it (Extra Attack) with the talent's rider on the first hit. Without a fitting
    weapon the talent cannot be used, and is left off the menu. ``paid_ft``: how much farther a strike paid for with Qi reaches."""
    by_id = {row.source_definition_id: row for row in actions}
    out = []
    for row in actions:
        typed = row.parameters.get("typed")
        # What a running ability offers ("while active, as your Action ...") has a Range of its own beside its parent's.
        mechanic = (mechanics.get(str(typed.get("source") or "")) or mechanics.get(str(typed.get("option_of") or ""))) if isinstance(typed, dict) else None
        reach = next((option["range"] for option in (mechanic or {}).get("options") or [] if option.get("range") and option["label"] == typed.get("option_label")),
                     (mechanic or {}).get("range")) or {}  # an option's own Range before the ability's
        conducted = typed.get("weapon_delivery") if isinstance(typed, dict) else None
        delivery = conducted or (mechanic or {}).get("weapon_delivery") or reach.get("weapon_delivery")
        if not delivery or typed.get("weapon") is not None or row.resolution_kind != "TYPED" \
                or any(effect.get("strike_with") == "armament" for effect in typed.get("effects") or []):  # the floating Armament strikes, no weapon in hand
            out.append(row)
            continue
        # A thrown (or ranged) delivery with a melee weapon that can be thrown uses the weapon's thrown attack.
        thrown = delivery.get("kind") in ("thrown", "ranged")
        fitting = [by_id.get(f"{weapon['action_id']}#thrown") if thrown and weapon["melee"] and f"{weapon['action_id']}#thrown" in by_id
                   else by_id[weapon["action_id"]] for weapon in weapon_kinds if weapon["action_id"] in by_id and _fits(weapon, delivery)]
        natural = _natural_strike(actions) if delivery.get("unarmed") else None
        if natural is not None:  # "a tempered weapon, unarmed strike, or glass edge" (Faultline Strike)
            fitting.append(natural)
        if not fitting and typed.get("unarmed_fallback"):
            fallback = typed["unarmed_fallback"]
            effects = [{**effect, "attack_kind": "unarmed", "on_hit": [{"type": "damage", "weapon_damage": True}, *(effect.get("on_hit") or [])]}
                       if isinstance(effect, dict) and effect.get("type") == "attack" else effect for effect in typed.get("effects") or []]
            out.append(row.model_copy(update={"target_kind": "HOSTILE_ENTITY", "range_ft": 5, "radius_ft": None, "parameters": {
                **row.parameters, "typed": {**typed, "effects": effects, "weapon": copy.deepcopy(fallback["weapon"]),
                                            "numbers": {**(typed.get("numbers") or {}), "attack_bonus": fallback["attack_bonus"]}},
                "expected_damage": int(row.parameters.get("expected_damage") or 0) + int(fallback["weapon"]["fixed_damage"])}}))
            continue
        if not fitting and conducted:
            continue
        if not fitting:
            wanted = " ".join(part for part in (delivery.get("family"), delivery.get("kind") if delivery.get("kind") != "any" else None) if part)
            diagnostics.append(f"{row.display_name}: needs {'an' if (wanted or 'a')[0] in 'aeiou' else 'a'} {wanted or 'fitting'} weapon")
            continue
        base = max(fitting, key=lambda weapon: (int(weapon.parameters.get("expected_damage") or 0), weapon.source_definition_id))
        base_typed = base.parameters["typed"]
        base_attack = base_typed["effects"][0]
        weapon_hits = [hit for hit in base_attack.get("on_hit") or []]
        # "Use Dexterity for attack and damage with ... non-Heavy melee weapons during" it.
        other = delivery.get("ability")
        own_mod = int(typed["numbers"]["key_mod"]) if other == "key" else mods.get(other, 0)
        better = max(0, own_mod - int(base_typed["weapon"].get("ability_modifier") or 0)) if other and (other == "key" or not _has_property(
            str(base_typed["weapon"].get("properties") or ""), "Heavy")) else 0
        special = bool(delivery.get("special_attack"))
        effects = []
        for effect in typed.get("effects") or []:
            if not (isinstance(effect, dict) and effect.get("type") == "attack"):
                effects.append(effect)
                continue
            # The weapon deals its damage; the talent's own weapon-damage restatement is dropped, its extra dice kept.
            own = [hit for hit in effect.get("on_hit") or [] if isinstance(hit, dict)
                   and (conducted or not (hit.get("type") == "damage" and (hit.get("weapon_damage") or not (hit.get("dice") or hit.get("dice_by_cl")))))]
            # A talent whose own on-hit already states a real replacement damage amount (Close Haft Strike's
            # "1d4 + ability modifier bludgeoning", not the weapon's own dice) means the printed text is not
            # "normal weapon damage, then X": drop the weapon's own flat damage hit so the two don't both land
            # (owner martial 2026-09-28; the weapon's other on-hit effects -- enchantments, mastery -- still ride).
            if not conducted and any(isinstance(hit, dict) and hit.get("type") == "damage" and (hit.get("dice") or hit.get("dice_by_cl") or hit.get("flat"))
                                     for hit in own):
                weapon_hits = [hit for hit in weapon_hits if not (isinstance(hit, dict) and hit.get("type") == "damage" and hit.get("weapon_damage"))]
            if special:
                own = [{**hit, "first_hit_only": True} for hit in own]
            effects.append({**effect, "attack_kind": "unarmed" if base is natural else "weapon", "count": int(base_attack.get("count") or 1) if special else int(effect.get("count") or 1),
                            "on_hit": [*copy.deepcopy(weapon_hits), *own],
                            **({"on_miss": copy.deepcopy(base_attack["on_miss"])} if base_attack.get("on_miss") else {})})
        weapon = copy.deepcopy(base_typed["weapon"])
        if delivery.get("also_types"):  # "choosing Slashing or Piercing when attacking with a glass edge"
            weapon["damage_types"] = list(dict.fromkeys([*(weapon.get("damage_types") or [weapon["damage_type"]]), *delivery["also_types"]]))
        if better:
            weapon.update(ability=other, ability_modifier=mods[other])
            if weapon.get("damage"):
                weapon["damage"]["modifier"] = int(weapon["damage"].get("modifier") or 0) + better
            else:
                weapon["fixed_damage"] = int(weapon.get("fixed_damage") or 0) + better
        new_typed = {**typed, "effects": effects, "weapon": weapon,
                     "numbers": {**(typed.get("numbers") or {}), "attack_bonus": int(base_typed["numbers"]["attack_bonus"]) + better,
                                 "save_dc": int((typed.get("numbers") or {}).get("save_dc") or base_typed["numbers"].get("save_dc") or 10)},
                     "range_ft": base_typed.get("range_ft"), "long_range_ft": base_typed.get("long_range_ft"),
                     "mastery": base_typed.get("mastery"), "mundane": base_typed.get("mundane"), "delivered_by": base.source_definition_id}
        per_attack = int(base.parameters.get("expected_damage") or 0) // max(1, int(base_attack.get("count") or 1))
        delivery_range = delivery_range_ft(base)
        if (conducted or {}).get("longer"):
            new_typed["range_ft"] = max(int(new_typed["range_ft"] or 0), int(conducted["longer"]))
            delivery_range = max(delivery_range, new_typed["range_ft"])
        if reach.get("overrides_weapon"):
            # A reviewed technique can print a shorter normal/long range than its delivering weapon.
            normal = int(reach["feet"])
            delivery_range = int(reach.get("long_feet") or normal)
            new_typed.update(range_ft=normal, long_range_ft=delivery_range)
        if reach.get("at_most_ft"):  # "weapon range or 120 ft, whichever is lower"
            most = int(reach["at_most_ft"])
            delivery_range = min(delivery_range, most)
            new_typed.update({key: min(int(new_typed[key]), most) for key in ("range_ft", "long_range_ft") if new_typed.get(key)})
        if paid_ft and RESOURCE_IDS["qi"] in dict(row.costs):
            delivery_range += paid_ft
            for key in ("range_ft", "long_range_ft"):
                if new_typed.get(key):
                    new_typed[key] += paid_ft
        count = sum(int(effect.get("count") or 1) for effect in effects if effect.get("type") == "attack") or 1
        out.append(row.model_copy(update={
            "display_name": f"{base.display_name}: {row.display_name}" if special else row.display_name,
            # A line or burst of the weapon's cuts keeps its own aim.
            **({} if (typed.get("area") or {}).get("size_ft") else {"target_kind": "HOSTILE_ENTITY", "range_ft": delivery_range, "radius_ft": None}),
            "parameters": {**row.parameters, "typed": new_typed, "expected_damage": per_attack * count + int(row.parameters.get("expected_damage") or 0)}}))
        if (conducted or {}).get("volley") and row.economy is EconomyKind.ACTION:
            out += _volleys(out[-1], base, actions, per_attack)
    return out


def _volleys(carrier: ActionDefinition, base: ActionDefinition, actions: list[ActionDefinition], per_attack: int) -> list[ActionDefinition]:
    """A technique carried by one attack of a weapon (_conducted), carried by more of them for 1 Qi each: by the Attack action's
    others, or by the attack that follows as a Bonus Action (Barrage). What it does for its user comes once."""
    from .action_variants import extend_variant

    qi, typed = RESOURCE_IDS["qi"], carrier.parameters["typed"]
    strike, carried = next(effect for effect in typed["effects"] if effect.get("type") == "attack"), int(carrier.parameters["expected_damage"]) - per_attack
    flag, out, pb = f"carried:{carrier.source_definition_id}", [], int(typed["numbers"]["pb"])
    follows = [row for row in actions if row.source_definition_id.startswith(f"{base.source_definition_id}#follow_up_") and row.parameters["typed"]["effects"][0].get("type") == "attack"]
    alone = typed.get("opens") or []
    typed["opens"] = [*alone, flag] if follows else alone
    for count in range(2, min(int(base.parameters["typed"]["effects"][0].get("count") or 1), pb) + 1):
        costs = tuple({**dict(carrier.costs), qi: dict(carrier.costs).get(qi, 0) + count - 1}.items())
        more = {**strike, "count": count, "on_hit": [{**hit, "first_hit_only": True} if hit.get("applies_to") == "self" else hit for hit in strike["on_hit"]]}
        out.append(extend_variant(carrier.model_copy(update={
            "source_definition_id": f"{carrier.source_definition_id}_x{count}", "display_name": f"{carrier.display_name}, {count} attacks", "costs": costs,
            "parameters": {**carrier.parameters, "expected_damage": (per_attack + carried) * count,
                           "typed": {**typed, "opens": typed["opens"] if count < pb else alone, "effects": [more if effect is strike else effect for effect in typed["effects"]]}}}),
            choice("volley", f"x{count}", f"{count} attacks carry it", cost_delta(costs, carrier.costs))))
    for follow in follows:
        shot = {**follow.parameters["typed"]["effects"][0], "on_hit": [hit for hit in strike["on_hit"] if hit.get("applies_to") != "self"]}
        out.append(follow.model_copy(update={
            "source_definition_id": f"{carrier.source_definition_id}_{follow.source_definition_id.rsplit('#', 1)[1]}",
            "display_name": f"{follow.display_name}, carrying {carrier.display_name}", "costs": (*follow.costs, (qi, 1)),
            "parameters": {**follow.parameters, "requires_turn_flag": flag, "expected_damage": int(follow.parameters["expected_damage"]) + carried,
                           "typed": {**typed, "opens": [], "weapon": follow.parameters["typed"]["weapon"], "effects": [shot]}}}))
    return out


def _natural_strike(actions: list[ActionDefinition]) -> ActionDefinition | None:
    """The fighter's own unarmed or natural attack, without a modifier's variants."""
    return next((row for row in actions if ".natural." in row.source_definition_id
                 and (row.parameters.get("typed") or {}).get("weapon")
                 and not (row.parameters["typed"].get("modifier") or row.parameters["typed"].get("variant_of"))), None)


def _bind_unarmed_strikes(actions: list[ActionDefinition]) -> list[ActionDefinition]:
    """Explicitly reviewed special Unarmed Strikes use the fighter's own natural attack.

    The ordinary weapon-delivery pass cannot select a natural attack. Reuse its compiled
    dice and attack bonus, including Iron Fist's level and occupied-hand rules.
    """
    natural = _natural_strike(actions)
    if natural is None:
        return actions
    base = natural.parameters["typed"]
    result = []
    for row in actions:
        typed = row.parameters.get("typed") or {}
        if not any(effect.get("strike_with") == "unarmed" for effect in typed.get("effects") or []):
            result.append(row)
            continue
        typed = {**typed, "weapon": copy.deepcopy(base["weapon"]),
                 "numbers": {**typed["numbers"], "attack_bonus": base["numbers"]["attack_bonus"]}}
        result.append(row.model_copy(update={"parameters": {**row.parameters, "typed": typed}}))
    return result


def _weapon_dice(actions: list[ActionDefinition], weapon_kinds: list[dict[str, Any]], mechanics: dict[str, Any]) -> list[ActionDefinition]:
    """An ability that prints its damage in "weapon damage dice" ("ten weapon damage dice plus twice your ability modifier":
    Barrage's Heaven-Splitting Line, Hundred-Arrow Passage, Needle-Rain Burst, Ten-Thousand Projectile Rain, One Arrow
    Becomes Ten Thousand): the authority carries the printed dice count with ``dice.weapon``, and the die size and the damage
    type come from the weapon that ability is made with -- the weapon a weapon attack was delivered with, else the biggest
    ranged or thrown weapon the character carries (sweep sw-athletics: they had rolled no dice at all). With no such weapon
    the authority's own die size stands. A burst printed with "Range: Weapon range" is aimed within that weapon's range
    instead of being centred on the user.

    An ability that names its weapon ("one Bow weapon damage die", "the normal weapon damage die of each weapon in your Qualifying
    Pair") types ``dice.weapon_group`` next to ``dice.weapon``: a weapon-proficiency group of combat/rules/weapon_specials
    ("bow", "polearm", ...), ``melee`` for any melee weapon (a Draw Weapon, which the sheet does not record), or ``pair`` for the
    Qualifying Pair (the smaller of its two biggest dice when they differ, so the roll is never more than printed)."""
    by_id = {row.source_definition_id: row for row in actions}
    groups = (_weapon_rules().get("proficiency") or {}).get("groups") or {}

    def biggest(kinds: list[dict[str, Any]], *, thrown: bool) -> list[ActionDefinition]:
        """The attack rows of these weapons, the biggest die first (a melee weapon that can be thrown counts as its thrown attack)."""
        rows = []
        for kind in kinds:
            row = (by_id.get(f"{kind['action_id']}#thrown") if thrown and kind["thrown"] and kind["melee"] else None) or by_id.get(kind["action_id"])
            if row is not None and ((row.parameters.get("typed") or {}).get("weapon") or {}).get("damage", {}).get("sides"):
                rows.append(row)
        return sorted(rows, key=lambda row: (int(row.parameters["typed"]["weapon"]["damage"]["sides"]),
                                             int(row.parameters["typed"]["weapon"]["damage"].get("count") or 1)), reverse=True)

    best = next(iter(biggest([kind for kind in weapon_kinds if kind["ranged"] or kind["thrown"]], thrown=True)), None)
    grouped: dict[str, dict[str, Any] | None] = {}

    def weapon_of(group: Any) -> dict[str, Any] | None:
        """The weapon a ``dice.weapon`` is rolled with: the one named by its group, else the biggest ranged or thrown weapon."""
        if not group:
            return best.parameters["typed"]["weapon"] if best else None
        if str(group) not in grouped:
            members = [kind for kind in weapon_kinds if (kind["melee"] if group == "melee" else kind.get("pairable") if group == "pair"
                                                         else kind["item_id"].split(".")[-1] in groups.get(str(group), ()))]
            rows = biggest(members, thrown=False)
            weapon = copy.deepcopy(rows[0].parameters["typed"]["weapon"]) if rows else None
            if weapon and group == "pair":  # one die of each weapon, added: the pair's smaller die for both when they differ
                weapon["damage"]["sides"] = int(rows[min(1, len(rows) - 1)].parameters["typed"]["weapon"]["damage"]["sides"])
            grouped[str(group)] = weapon
        return grouped[str(group)]

    out = []
    for row in actions:
        typed = row.parameters.get("typed")
        if row.resolution_kind != "TYPED" or not isinstance(typed, dict) or not any(
                isinstance(effect.get("dice"), dict) and effect["dice"].get("weapon") for effect in _walk(typed.get("effects") or [])):
            out.append(row)
            continue
        typed = copy.deepcopy(typed)
        before = _expected_damage(row.parameters["typed"]["effects"], typed.get("numbers") or {}, weapon=row.parameters["typed"].get("weapon"), source=row.source_definition_id)
        for effect in _walk(typed["effects"]):
            dice = effect.get("dice")
            if not (isinstance(dice, dict) and dice.get("weapon")):
                continue
            weapon = typed.get("weapon") or weapon_of(dice.get("weapon_group"))
            if (weapon or {}).get("damage", {}).get("sides"):
                dice["sides"] = int(weapon["damage"]["sides"])
                if not effect.get("damage_types"):
                    effect["damage_types"] = list(weapon.get("damage_types") or [str(weapon.get("damage_type") or "UNTYPED")])
        after = _expected_damage(typed["effects"], typed.get("numbers") or {}, weapon=typed.get("weapon"), source=row.source_definition_id)
        update: dict[str, Any] = {"parameters": {**row.parameters, "typed": typed,
                                                 "expected_damage": int(row.parameters.get("expected_damage") or 0) + after - before}}
        mechanic = mechanics.get(str(typed.get("option_of") or typed.get("source") or "")) or {}
        if row.target_kind == "SELF" and best is not None and (mechanic.get("range") or {}).get("kind") == "weapon" and (mechanic.get("area") or {}).get("size_ft"):
            update.update(target_kind="CELL", range_ft=best.range_ft)
        out.append(row.model_copy(update=update))
    return out


_LASTING = ("minutes", "rounds", "hours", "scene", "until_start_of_next_turn", "until_end_of_next_turn", "until_end_of_your_next_turn", "turn", "special")
# The zone record's general fields (combat/zones.py): a reviewed row states them on the zone
# effect it makes and _zone_spec copies each once into the compiled spec. They are the record's
# own vocabulary -- who the area rides, how long it lasts, where it is centred, who sees through
# it, how big it is -- never a per-ability name. A row that states none is unchanged.
_ZONE_RECORD_KEYS = ("name", "anchor_id", "until_cleared", "center", "trap", "unoccupied", "ground_state", "own_ground", "size_delta_ft", "size_while", "modes", "mode", "modes_while",
                     "lightly_obscured_viewer_ids", "owner_sees", "team_sees", "visual", "deals", "leash_ft", "leash_from", "serves_as", "part_of_area", "at_once", "holds_marks", "dispels", "suppresses", "mark", "becomes", "second_area", "also_at",
                     "centre_object", "shots", "shot_cover", "overlap", "lift", "ask_place", "count", "apart", "more_blocks", "at_least", "talents", "bars_shapes", "joins", "closed_in", "along", "around", "facets", "replaces", "keeps_objects", "divides", "line", "sections")
_ZONE_WORDS = re.compile(r"\bterrain\b|\barea becomes\b|\bremains? (?:where|in place)|\bobscured\b|\b(?:cloud|fog|mist|smoke|field|zone|"
                         r"domain|wall|pool|patch|ring|circle|aspect of|aura|fragrance|dreamscape)\b|\benters? (?:the|its|that) (?:area|zone|field)|"
                         r"\bstarts? (?:its|their) turn (?:in|inside|within)", re.I)
_ENTER = re.compile(r"\benter(?:s|ing)?\b(?!\s+(?:a|the)\s+space\s+within)", re.I)
_START = re.compile(r"\bstart(?:s|ing)? (?:its|their|a) turn\b|\bbegins? (?:its|their) turn\b", re.I)
# The Bible's start-of-turn wording: "starting turn inside", "starting their turn within 20 feet",
# "entering/starting turn", "on turn start", subjectless bullet fragments ("starting turn inside
# forces a save"). The old text said "starts its turn inside" the area.
_START_PRINTED = re.compile(r"\b(?:an? |each )?(?:hostile |enemy |allied )?(?:creature|enemy|enemies|ally|allies|target|foe|foes)s? (?:that )?"
                            r"(?:(?:entering|enters?)(?: or|/) )?(?:starts?|begins?|starting|beginning) (?:(?:its|their) )?turn (?:inside|in|within|on|grounded|touching)\b"
                            r"|\b(?:entering|enters?)(?: or|/) ?starting (?:(?:its|their) )?turn\b"
                            r"|\bstarting (?:(?:its|their) )?turn (?:inside|in|within|on|grounded|touching)\b"
                            r"|\bstart of (?:each )?(?:enemy's |their |its )?(?:turn|each turn) (?:inside|in|within)\b"
                            r"|\b\(start of turn inside\)"
                            r"|\bon entry or turn start\b|\bon turn start(?=\s*(?:\(|:|,|or\b))", re.I)


# Charge-worker 2026-09-28 (Earth's Earthbind Line, Set Foundation): a line-shaped zone's own "crosses the
# line" is a real geometric crossing (combat/zones.py's on_moved/_crosses_line), not the "enter" moment
# above (which fires on stepping onto the line's own cells and would also fire for a creature that steps
# on and stops, or backs out the way it came -- neither is "crossing" it).
_CROSS = re.compile(r"\bcrosses?\b|\bmoves? across\b", re.I)
# "Moves at least N feet across, out of, or through your Lattice/Foundation Spaces" (Ice's Crystallize
# Path, Earth's Set Foundation): the same shape as a named terrain's move_through (Ash Terrain), but for an
# ability's own area rather than a terrain.json entry, so it is read straight off the ability's own text.
_MOVE_ACROSS = re.compile(r"moves? at least (\d+) feet (?:across|out of|through)", re.I)
_MATERIAL_BY_ASPECT = {
    "ash": "ash", "magma": "lava", "lava": "lava", "fire": "fire", "flame": "fire", "ice": "ice", "frost": "frost", "cold": "frost",
    "water": "water", "tide": "water", "rain": "water", "earth": "stone", "stone": "stone", "mountain": "stone", "wood": "vines",
    "plant": "thorns", "thorn": "thorns", "flower": "vines", "poison": "poison", "venom": "poison", "disease": "miasma", "plague": "miasma",
    "lightning": "lightning", "thunder": "lightning", "storm": "lightning", "darkness": "darkness", "shadow": "darkness", "night": "darkness",
    "light": "radiance", "sun": "radiance", "moon": "radiance", "radiance": "radiance", "smoke": "smoke", "mist": "fog", "fog": "fog",
    "cloud": "fog", "air": "wind", "wind": "wind", "blood": "blood", "sand": "sand", "death": "grave", "grave": "grave", "bone": "grave",
    "metal": "metal", "iron": "metal", "formation": "glyphs", "array": "glyphs", "talisman": "glyphs", "ink": "glyphs", "seal": "glyphs",
    "spirit": "spirit", "soul": "spirit", "ghost": "spirit", "illusion": "illusion", "mirror": "illusion", "dream": "illusion",
    "stars": "stars", "star": "stars", "void": "stars", "sound": "sound", "music": "sound", "thread": "web", "silk": "web", "web": "web",
    "verdant": "vines", "vitality": "vines", "predator": "blood", "phasing": "illusion", "imbuement": "glyphs", "drain": "blood", "primal chaos": "fog",
    "puppetry": "web", "gravity": "stars", "karma": "glyphs", "fortune": "glyphs", "time": "glyphs", "space": "stars",
    "fate": "glyphs", "yang": "radiance", "yin": "darkness", "chains": "metal", "sword": "metal", "sabers": "metal", "force": "wind",
    "beauty": "radiance", "alchemy": "miasma", "glass": "glass", "wax": "wax", "candle": "wax", "guardian": "metal",
    "barrage": "metal", "spear": "metal", "pressure": "spirit", "salt": "sand", "lotus": "vines", "insect": "web", "swarm": "web",
    "rot": "miasma", "decay": "miasma", "sky": "wind", "snow": "frost",
    "heaven": "radiance", "dragon": "fire", "phoenix": "fire", "tiger": "stone", "unmaking": "darkness",
    "destruction": "rubble", "ruin": "rubble", "hunger": "blood", "daemonic": "blood", "shield": "metal", "berserker": "blood",
}
_TERRAIN_WORDS = re.compile(r"\b(?i:difficult terrain)\b|\b[A-Z][a-z]+ Terrain\b|\b(?i:rubble|crater\w*|cracked terrain)\b")
_TERRAIN_MADE = re.compile(r"\b(?:becomes?|is|are|creat\w*|treats?|counts? as|fills?|leav\w*|turns? (?:in)?to|collapses?)\b", re.I)
_TERRAIN_NOT_MADE = re.compile(r"\bignor\w*|\bdoes(?:n.t| not) (?:create|count|cost)|\bnot (?:real|create)|\bmov\w* through\b|\bpass\w* through\b|"
                               r"\bspaces? of\b|\bcreature.s space|\bcreature spaces\b|\bwithout treating\b|\bfor you\b|\bstanding on\b|\billus\w*|\bReview\b|\b(?:the|that) (?:creature|target) treats\b", re.I)


def _barred_actions(text: str) -> list[str]:
    """The actions an area's talent takes from the creatures inside it ("Creatures inside move at half Speed and cannot
    take the Dash or Disengage actions": Thick Darkness) -- "dash" and/or "disengage", as condition rules no_dash and
    no_disengage (combat/ext/no_dash.py)."""
    match = re.search(r"\bcreatures inside\b[^.]*?\bcannot (?:take the )?\*{0,2}(Dash|Disengage)\*{0,2}(?: or \*{0,2}(Dash|Disengage)\*{0,2})?(?: actions?)?", text, re.I)
    return [] if not match else [word.lower() for word in match.groups() if word]


def _left_terrain(text: str) -> dict[str, Any] | None:
    """Ground an ability changes and leaves changed:
    Earthshaking Blow's "Broken Ground: The area becomes difficult terrain until repaired", Heaven-Weight Descent's
    "Create a 10-foot-radius area of rubble or cratered terrain", Glass Desert Judgment's "Glass Terrain is Difficult
    Terrain". Not a creature's space passed "as difficult terrain", and not terrain one ignores. Returns the sentence,
    the size it names and how long the ground stays changed (the scene unless the sentence says less)."""
    for sentence in re.split(r"(?<=[.;])\s+|\n|\"", text):
        if not _TERRAIN_WORDS.search(sentence) or not _TERRAIN_MADE.search(sentence) or _TERRAIN_NOT_MADE.search(sentence):
            continue
        if re.match(r"\s*(?:if|when|whenever)\b", sentence, re.I):  # "If the target is terrain, it becomes Molten Terrain": not every use
            continue
        size = re.search(r"(\d+)-foot", sentence)
        if re.search(r"until the end of your next turn", sentence, re.I):
            duration = {"kind": "until_end_of_next_turn", "amount": 1}
        elif re.search(r"until the end of (?:the current|this|your) turn", sentence, re.I):
            duration = {"kind": "turn", "amount": 1}
        elif re.search(r"until the start of your next turn", sentence, re.I):
            duration = {"kind": "until_start_of_next_turn", "amount": 1}
        else:
            duration = {"kind": "scene", "amount": 1}
        return {"sentence": sentence.strip(), "size_ft": int(size.group(1)) if size else None, "duration": duration,
                "hostile": bool(re.search(r"\bhostile\b|\benem(?:y|ies)\b|\bfor them\b", sentence, re.I))}
    return None


_WALL_FIELDS = ("span", "course", "walk_top", "touching", "release_prepared", "inside", "blocks_movement", "see_through", "obscures", "hinders_attacks", "cover", "move_cost", "difficult", "thick_ft", "height_ft", "walk_ft", "length_ft",
                "breach", "leaves", "enter", "on_open",
                "object", "base_altitude_ft", "placement", "ring")  # object: a solid wall's AC and hit points (docket 2026-09-28, combat/effect_cover.py); height_ft: the printed panel height (combat/zones.py sync_walls); base_altitude_ft/placement: a wall raised off the ground and its exact footprint (combat/effect_cover.py)


def _wall_rule(names: list[str], pb: int, cl: int = 1) -> dict[str, Any] | None:
    """The wall an ability raises (combat/rules/terrain.json "walls"), by its name or a talent that reshapes it
    ("Darkness + Wall of Darkness"), with its length worked out (Humble Wall grows with CL)."""
    from .zones import terrain_rules

    walls = terrain_rules().get("walls") or {}
    for name in names:
        rule = walls.get(str(name or "").strip().lower())
        if rule:
            return _sized_wall({**rule, "name": name}, pb, cl)
    return None


def _sized_wall(rule: dict[str, Any], pb: int, cl: int) -> dict[str, Any]:
    length = int(rule.get("length_ft") or 0) or (pb * int(rule["length_formula"].removeprefix("pb*")) if rule.get("length_formula") else 30)
    for least, feet in rule.get("length_by_cl") or []:
        if cl >= int(least):
            length = int(feet)
    return {**rule, "length_ft": length}


def _wall_fields(wall: dict[str, Any]) -> dict[str, Any]:
    return {key: copy.deepcopy(wall[key]) for key in _WALL_FIELDS if key in wall}


def _area_size_for_cl(area: dict[str, Any], cl: Any) -> int | None:
    """An area's size in feet, CL-scaled the same way dice_by_cl scales damage (worker w4-spirit, 2026-09-28: Domain
    Pressure's cone is 15/30/60 feet by CL band). ``size_ft_by_cl`` rows are ``[low_cl, high_cl, feet]``; unset or a
    plain ``size_ft`` behaves exactly as before."""
    size = area.get("size_ft")
    for row in area.get("size_ft_by_cl") or []:
        low, high, feet = row
        if int(low) <= int(cl or 1) <= int(high):
            size = int(feet)
    return size


def _area_blocks_for_cl(area: dict[str, Any], cl: Any) -> int | None:
    """How many connected cubes an area is made of at this Cultivation Level, for a printed "the area becomes two
    connected 10-foot cubes" table. ``blocks_by_cl`` rows are ``[low_cl, high_cl, count]``, read the way
    ``_area_size_for_cl`` reads ``size_ft_by_cl``; unset, or a single cube, behaves exactly as before."""
    blocks = area.get("blocks")
    for row in area.get("blocks_by_cl") or []:
        low, high, count = row
        if int(low) <= int(cl or 1) <= int(high):
            blocks = int(count)
    return blocks


def _area_size(area: dict[str, Any], row: ActionDefinition) -> int:
    """The area's size in feet; special areas may name it in words. Its cells are clipped to the map by area_cells."""
    cl = ((row.parameters.get("typed") or {}).get("numbers") or {}).get("cl")
    size = int(_area_size_for_cl(area, cl) or row.radius_ft or 0)
    if not size:
        found = re.search(r"(\d+)-foot", str(area.get("text") or area.get("evidence") or ""))
        size = int(found.group(1)) if found else 0
    return size


def _texts(mechanic: dict[str, Any], *, shared_zone: bool = False, own_choice: str | None = None) -> str:
    parts = [str((mechanic.get("activation") or {}).get("trigger") or "")]
    description = mechanic.get("description")
    parts += list(description) if isinstance(description, list) else [str(description or "")]
    own = str(own_choice or "").strip().lower()
    trees = [mechanic, *(mechanic.get("options") or [])]
    # Even an unlabeled printed menu can have a reviewed footprint owned by
    # one option. Its creation clause is not evidence of a sibling's area.
    parts += [str(effect.get("evidence") or "") for tree in trees for effect in _walk(tree.get("effects") or [])
              if not (shared_zone and effect.get("type") == "zone" and effect.get("area")
                      and tree is not mechanic and str(tree.get("label") or "").strip().lower() != own)]
    return " ".join(part for part in parts if part)


_MATERIAL_BY_NAME = (("falling star", "crater"), ("meteor", "crater"), ("crater", "crater"), ("descent", "crater"), ("glass", "glass"),
                     ("wax", "wax"), ("candle", "wax"), ("shatter", "cracked"), ("crack", "cracked"), ("fractur", "cracked"),
                     ("earthshak", "cracked"), ("stomp", "cracked"), ("quake", "cracked"), ("earth beats", "cracked"),
                     ("spear", "metal"), ("dawn", "radiance"), ("noon", "radiance"), ("sun", "radiance"), ("golden", "radiance"),
                     ("burial", "grave"), ("flood", "water"), ("river", "water"), ("monsoon", "water"), ("overgrowth", "vines"),
                     ("briar", "thorns"), ("lantern", "radiance"), ("sea", "water"), ("mountain", "stone"), ("demon", "blood"),
                     ("beast", "mud"), ("monkey", "vines"), ("ribbon", "web"), ("singularity", "stars"), ("seed", "vines"), ("elephant", "cracked"), ("darkness", "darkness"), ("shadow", "darkness"), ("light", "radiance"), ("radian", "radiance"), ("toxic", "poison"),
                     ("poison", "poison"), ("miasma", "miasma"), ("illusion", "illusion"), ("figment", "illusion"), ("mirror", "illusion"),
                     ("smoke", "smoke"), ("fog", "fog"), ("mist", "fog"), ("cloud", "fog"), ("ash", "ash"), ("ember", "fire"),
                     ("flame", "fire"), ("fire", "fire"), ("lava", "lava"), ("magma", "lava"), ("molten", "lava"), ("frost", "frost"),
                     ("ice", "ice"), ("snow", "frost"), ("storm", "lightning"), ("thunder", "lightning"), ("lightning", "lightning"),
                     ("charged", "lightning"), ("spark", "lightning"), ("wind", "wind"), ("gale", "wind"), ("cyclone", "wind"),
                     ("breath", "wind"), ("updraft", "wind"), ("turbulen", "wind"), ("sand", "sand"), ("dune", "sand"), ("mud", "mud"),
                     ("rut", "mud"), ("earth", "stone"), ("stone", "stone"), ("bearing ground", "stone"), ("grave", "grave"),
                     ("bone", "grave"), ("wither", "grave"), ("blood", "blood"), ("web", "web"), ("thread", "web"), ("string", "web"),
                     ("garden", "thorns"), ("thorn", "thorns"), ("impal", "thorns"), ("vine", "vines"), ("root", "vines"),
                     ("sword", "metal"), ("saber", "metal"), ("blade", "metal"), ("array", "glyphs"), ("seal", "glyphs"),
                     ("formation", "glyphs"), ("court", "glyphs"), ("bell", "sound"), ("song", "sound"), ("echo", "sound"),
                     ("star", "stars"), ("void", "stars"), ("dream", "illusion"), ("water", "water"), ("tide", "water"),
                     ("current", None), ("ink", "glyphs"),
                     # Domains and fields with no Aspect of their own (owner 2026-09-27: every zone should look like something)
                     ("drum", "sound"), ("mantra", "sound"), ("spoken", "sound"), ("taiji", "glyphs"), ("board", "glyphs"),
                     ("law", "glyphs"), ("hall", "glyphs"), ("dust", "sand"), ("weather", "wind"), ("sky", "wind"),
                     ("festival", "radiance"), ("heaven", "radiance"), ("witness", "radiance"), ("nightmare", "illusion"),
                     ("sleeping", "illusion"), ("missing", "illusion"), ("nonexist", "stars"), ("without between", "stars"),
                     ("handspan", "stars"), ("empty", "spirit"), ("stillness", "spirit"), ("meridian", "spirit"),
                     ("manifestation", "spirit"), ("treasury", "metal"), ("net", "web"), ("calamity", "radiance"),
                     ("pressure", "wind"), ("domain", "glyphs"),
                     # Complete authority spellings used with whole-word identity matching.
                     ("leaves", "vines"), ("foliage", "vines"),
                     ("dreamscape", "illusion"), ("turbulent", "wind"), ("cremation", "ash"), ("incenses", "smoke"),
                     ("incense", "smoke"), ("sandstorm", "sand"), ("waxen", "wax"), ("shattering", "cracked"),
                     ("impaling", "thorns"), ("moon", "stars"), ("cinder", "fire"), ("rain", "water"),
                     ("orchard", "vines"), ("dreams", "illusion"), ("strings", "web"), ("ashstorm", "ash"),
                     ("diagram", "glyphs"), ("sealing", "glyphs"), ("demons", "blood"), ("leaf", "vines"),
                     ("ribbons", "web"),
                     ("obsidian", "glass"), ("bloom", "vines"))
_GENERIC_ZONE_HINT_WORDS = frozenset({"cloud", "fog", "mist", "field", "area", "zone", "wall", "court", "domain",
                                      "hall", "garden", "seal", "formation", "array", "board", "pool", "patch",
                                      "ring", "circle", "aura", "weather", "heaven", "empty", "law", "demon", "calamity",
                                      "breath", "rain", "sealing"})
_MATERIAL_BY_GROUND = (("crater", "crater"), ("impact", "crater"), ("crack", "cracked"), ("fractur", "cracked"), ("broken", "cracked"),
                       ("rubble", "rubble"), ("glass", "glass"), ("wax", "wax"), ("molten", "lava"),
                       ("mud", "mud"), ("ice", "ice"), ("frozen", "ice"), ("sand", "sand"), ("water", "water"), ("flood", "water"),
                       ("thorn", "thorns"), ("root", "vines"), ("vine", "vines"))
_CREATES_DARKNESS = re.compile(r"\b(?:creates?|fills?|spreads?|becomes?|summons?|cloaks?)\b[^.,;]{0,40}\b(?:magical )?darkness\b|"
                               r"\b(?:magical )?darkness (?:fills|spreads|covers|within|in a|that)\b|\bheavily obscured by (?:magical )?darkness\b", re.I)
_DISPELS_DARKNESS = re.compile(r"\b(?:dispels?|ends?|suppress(?:es)?|pierces?|reveals?|through)\b[^.]{0,30}\bdarkness\b|"
                               r"\bdarkness\b[^.]{0,40}\b(?:is |are )?(?:suppressed|dispelled|ends?|revealed)\b", re.I)


@lru_cache(maxsize=None)
def mapped_name(value: str, *, generic: bool = False) -> str | None:
    return next((material for word, material in _MATERIAL_BY_NAME
                 if (word in _GENERIC_ZONE_HINT_WORDS) == generic
                 and re.search(rf"\b{re.escape(word)}\b", value)), None)


@lru_cache(maxsize=None)
def mapped_aspect(value: str) -> str | None:
    return next((material for word, material in _MATERIAL_BY_ASPECT.items()
                 if re.search(rf"\b{re.escape(word)}\b", value)), None)


def art_material(art: dict[str, Any]) -> str:
    text = _texts(art, shared_zone=True)
    ground = (_left_terrain(text) or {}).get("sentence")
    visual = _zone_visual(art, text, rule_json(TYPED_AUTHORITY)["aspect_names"], None, ground)
    record = _zone_record_fields([effect for effect in art["effects"] if effect["type"] == "zone"])
    return record.get("visual", {}).get("material", visual["material"])


def _zone_visual(mechanic: dict[str, Any], text: str, aspect_names: dict[str, str], obscured: str | None,
                 ground: str | None = None) -> dict[str, Any]:
    """How the table draws a zone: explicit visual, terrain it creates, then its identity (name, element, Aspect).

    Do not infer a material from the whole rules text: interaction clauses such as "Fire damage affects this" or
    "Cold damage destroys it" describe a counter to the zone, not what the zone looks like.
    """
    forged = mechanic.get("kind") == "forged_technique"
    name = "" if forged else str(mechanic.get("name") or "").lower()
    aspect = str(aspect_names.get(str(mechanic.get("aspect_id") or ""), "") or "").lower()
    element = str(mechanic.get("element") or "").lower()
    subpath = str(mechanic.get("subpath") or mechanic.get("subpath_name") or mechanic.get("subpath_id") or "").lower()
    if subpath.startswith("tianxia."):
        # The namespace/classification prefix is not an appearance hint.
        subpath = subpath.rsplit(".", 1)[-1]
    subpath = re.sub(r"[._]+", " ", subpath)
    identity = " ".join((name, element, aspect, subpath))
    declared = (mechanic.get("visual") or {}).get("material")
    if not isinstance(declared, str) or not declared.strip():
        declared = None
    by_ground = next((value for word, value in _MATERIAL_BY_GROUND if re.search(rf"\b{word}", ground or "", re.I)), None)
    # Specific words in the printed ability name win first (Toxic Cloud is poison;
    # Volcanic Smoke is smoke). Element, subpath, then Aspect supply identity when
    # the name only says a broad form such as Court or Field. Match whole words so
    # Light cannot accidentally match Lightning.
    by_specific_name = mapped_name(name)
    by_element = mapped_name(element) or mapped_aspect(element)
    by_subpath = mapped_name(subpath) or mapped_aspect(subpath)
    by_aspect = mapped_aspect(aspect)
    by_form = mapped_name(identity, generic=True)
    material = declared or by_ground or by_specific_name or by_element or by_subpath or by_aspect or by_form or "generic"
    light = None
    lit = re.search(r"\b(bright|dim) light\b(?:[^.]{0,60}?(\d+)-foot)?", text, re.I) or re.search(r"(\d+)-foot[^.]{0,40}\b(bright|dim) light", text, re.I)
    if lit:
        groups = [group for group in lit.groups() if group]
        level = next((group.lower() for group in groups if group.lower() in ("bright", "dim")), "dim")
        radius = next((int(group) for group in groups if group.isdigit()), 20)
        # A radius read out of the prose is a fallback only: it is labelled, and the curated row below replaces it.
        light = {"radius_ft": radius, "level": level, "color": "#bfe8ff" if material in ("spirit", "grave", "frost", "ice") else "#ffd28a",
                 "provenance": "inferred"}
    light_row = light_sources.row(str(mechanic.get("mechanic_id") or ""))
    printed = light_sources.light(str(mechanic.get("mechanic_id") or ""))
    if light_row and light_row.get("state"):
        # The lasting state is already the sole light provider, not its effect field.
        light = None
    elif printed is not None:
        # combat/rules/light_sources.json (spec §8.2) wins over the prose guess: the printed Bright and Dim radii
        # are not always both on the one clause the regex reads ("Bright Light in a 20-foot radius and Dim Light for
        # another 20 feet" is bright 20 / dim 40), so the ability's zone carries the table's numbers, not a guess.
        light = {**printed, "radius_ft": printed.get("bright_ft") or printed.get("dim_ft"),
                 "level": "bright" if printed.get("bright_ft") else "dim",
                 **({"color": light["color"]} if light else {})}
    darkness = bool(_CREATES_DARKNESS.search(text)) and not _DISPELS_DARKNESS.search(text) or material == "darkness" and name.strip() == "darkness"
    return {**(mechanic["visual"] if forged else {"material": "darkness" if darkness else material}), "obscured": obscured, "light": light, "darkness": darkness}


def _zone_record_fields(stated_zones: list[dict[str, Any]]) -> dict[str, Any]:
    """The general zone-record fields a reviewed row states on its zone effects, one copy each.

    ``visual`` merges key by key because the printed look already fills it. Absent keys are
    omitted, so the compiled spec keeps what the printed text gave it (combat/zones.py reads
    each field by presence).
    """
    fields: dict[str, Any] = {}
    for effect in (effect for effect in stated_zones if not effect.get("menu")):
        for key in _ZONE_RECORD_KEYS:
            if key not in effect:
                continue
            if key == "visual":
                fields["visual"] = {**fields.get("visual", {}), **copy.deepcopy(effect[key])}
            else:
                fields[key] = copy.deepcopy(effect[key])
    return fields


def _zone_spec(row: ActionDefinition, mechanic: dict[str, Any], aspect_names: dict[str, str]) -> dict[str, Any] | None:
    """Compile a lasting zone, with an optional effect-local area.

    A zone effect may supply ``area`` when its persistent footprint
    differs from the action's targeting area. Absent retains the action area;
    this metadata applies to any ability and does not alter its target selection.
    A zone effect that states its own object ``duration`` also states how long the area
    lasts, which is the only place some printed talents print it: an ability whose modes
    each name their own length ("Create a 60-foot-radius field until the end of your next
    turn" inside one chosen mode) has no single action-level Duration line. Such a row
    applies only when the action's own duration is not already lasting, so an area whose
    lifetime the action states keeps the action's stated lifetime.
    """
    from .typed_executor import duration_round_count, duration_turn, rules

    typed = row.parameters.get("typed") or {}
    effects = list(_walk(typed.get("effects") or []))
    has_zone = any(effect.get("type") == "zone" for effect in effects)
    # What a running ability offers carries the whole ability's text, so only its own effects say that it makes an area.
    if not has_zone and "+" in str(typed.get("source") or "").rsplit(".", 1)[-1]:
        return None
    # An effect operating on an existing zone, laying its own ground patch, or calling a creature (its size is the
    # creature's reach) does not itself create another.
    if not has_zone and any(effect.get("type") in ("move_zone", "terrain_patch", "change_ground", "ground_trail", "move_ground", "summon") or effect.get("zone_of") for effect in effects):
        return None
    local_area = next((effect["area"] for effect in effects
                       if effect.get("type") == "zone" and effect.get("area")), None)
    area = local_area or typed.get("area") or mechanic.get("area") or {}
    if area.get("size_ft_by_cl"):
        area = {**area, "size_ft": _area_size_for_cl(area, (typed.get("numbers") or {}).get("cl"))}
    size = _area_size(area, row)
    stated_zones = [effect for effect in typed.get("effects") or [] if isinstance(effect, dict) and effect.get("type") == "zone"]
    record = _zone_record_fields(stated_zones)
    duration = typed.get("duration") or {}
    lasting = bool(duration.get("concentration")) or str(duration.get("kind") or "") in _LASTING
    zone_durations = (effect.get("duration") for effect in effects if effect.get("type") == "zone")
    row_duration = next((value for value in
                         ({"kind": value, "amount": 1} if isinstance(value, str) else value
                          for value in zone_durations)
                         if isinstance(value, dict) and (
                             (kind := str(value.get("kind") or "")) in _LASTING
                             or duration_round_count(kind) is not None
                             or duration_turn(kind) is not None
                             or kind in (rules().get("duration_rounds") or {}).get("lasts_the_fight", ()))), None)
    if row_duration is not None and not lasting:
        duration, lasting = dict(row_duration), True
    text = _texts(mechanic, shared_zone=True, own_choice=typed.get("option_label"))
    # Everything read out of this text below (_left_terrain, obscured/darkness, _zone_visual, follows_owner,
    # spreads, move_through, the printed start moment) is a property of the shared area, so it must hold for
    # every choice: wording that belongs to one choice alone stays typed in that row's own effects.
    left = _left_terrain(text)
    if left and not lasting:  # an instant strike that leaves broken ground: the ground stays broken
        duration, lasting = dict(left["duration"]), True
    size = size or int((left or {}).get("size_ft") or 0) or (5 if left else 0)
    level = published_total((typed.get("numbers") or {}).get("pb"), default=2), int((typed.get("numbers") or {}).get("cl") or 1)
    stated_wall = next((effect["wall"] for effect in stated_zones if effect.get("wall")), None)
    wall = _sized_wall(stated_wall, *level) if stated_wall else _wall_rule([mechanic.get("name"), *str(row.display_name or "").split(" + ")], *level)
    ring = bool(wall and wall.get("ring"))  # a wall around the ability's own area
    if wall and not ring:
        size, lasting, left = int(wall["length_ft"]), True, None
        if row_duration is None and str(duration.get("kind") or "") not in _LASTING and not duration.get("concentration"):
            duration = {"kind": "minutes", "amount": 1, "concentration": False}
        area = area if area.get("shape") == "path" else {"shape": "wall", "size_ft": size, "thick_ft": int(wall.get("thick_ft") or 5)}
    # Targeting geometry is not evidence of a persistent zone: the duration
    # may belong to an object or condition created at the selected squares.
    # A typed zone effect is enough on its own, even without printed prose.
    # A terrain wall matched by name (combat/rules/terrain.json "walls") is the zone the ability raises, even when
    # its printed text names its sections "panels" and never says the word wall (Blackglass Rampart).
    names = list(area.get("terrain") or [])
    # A row that says the area lasts until cleared is lasting by its own words, whatever round
    # count its action carries (the crater a falling star leaves).
    # A lasting sized area whose row carries no typed effects resolves only as the area it
    # leaves, so that typed shape is zone evidence on its own. The prose words in the description and
    # evidence are display text, not typed data, and a base left
    # without a zone_spec then drops out of publication while its augment toggles (which carry effects)
    # stay, leaving toggles that name a missing action.
    only_the_area = not typed.get("effects")
    along = any(effect.get("along") for effect in stated_zones)  # its ground is what its lines run over: no size of its own
    if not (size or along) or not (lasting or record.get("until_cleared")) or not (wall or has_zone or left or names or only_the_area or _ZONE_WORDS.search(text)):
        return None
    from .zones import terrain_rules

    rules = terrain_rules()
    known = rules.get("terrains", {})
    terrain = [known[name] for name in names]
    lowered = text.lower()
    difficult = next((row_["difficult"] for row_ in terrain if row_.get("difficult")), None) or (
        ("hostile" if left["hostile"] else "all") if left and re.search(r"difficult terrain|rubble|crater", left["sentence"], re.I) else None) or (
        ("hostile" if re.search(r"difficult terrain for (?:hostile|enem)|hostile creatures[^.]{0,40}treat[^.]{0,30}difficult terrain", lowered) else "all")
        if "difficult terrain" in lowered else None)
    obscured = next((row_["obscured"] for row_ in terrain if row_.get("obscured")), None) or (
        "heavy" if "heavily obscured" in lowered else "light" if "lightly obscured" in lowered else None)
    stated = next((effect for effect in typed.get("effects") or [] if isinstance(effect, dict) and effect.get("type") == "zone" and "obscured" in effect), None)
    if stated is not None:  # a reviewed zone says whether it obscures (Ten-Thousand Motions only names "heavily obscured" as a mark trigger)
        obscured = stated["obscured"] or None
    stated_difficult = next((effect for effect in typed.get("effects") or []
                             if isinstance(effect, dict) and effect.get("type") == "zone" and "difficult" in effect), None)
    if stated_difficult is not None:  # including explicit false: "not difficult terrain"
        difficult = stated_difficult["difficult"] or None
    triggers = []
    # "cast_only" marks an effect of the moment the area is made ("When you create the Current, choose one creature ...",
    # Tidal Wave's wave): it is not what a creature entering the area meets later.
    effects = [effect for effect in typed.get("effects") or [] if isinstance(effect, dict) and not effect.get("cast_only")
               and effect.get("type") not in ("zone", "spend_resource", "gain_resource", "movement", "teleport") and effect.get("applies_to") != "self"]
    moments = [moment for moment, pattern in (("enter", _ENTER), ("start", _START)) if pattern.search(text)]
    # The typing's evidence often leaves out "When an enemy starts its turn inside the Domain" (fight audit 2026-09-29: 24
    # domains and fields had their area but no start-of-turn save); the printed text says it.
    printed = _rules_text().get(str(mechanic.get("mechanic_id") or ""), "")
    printed_start = _START_PRINTED.search(printed)
    if printed_start and "start" not in moments:
        moments.append("start")
    if area.get("shape") == "line" and _CROSS.search(text):
        # Earthbind Line: "crosses the line" is its own moment (combat/zones.py's on_moved/_crosses_line),
        # not "enter" -- gated to a line-shaped area since "crosses" has no directional meaning for a blob.
        moments.append("cross")
    if effects and moments:  # the ability is already a zone: "enters the Updraft / the aura ... or starts its turn there"
        # "A creature that enters the area ... or starts its turn there makes a save": the ability's own effects again then.
        triggers.append({"id": f"{row.source_definition_id}:own", "name": mechanic.get("name"), "on": moments,
                         "who": trigger_who(effects),
                         "effects": copy.deepcopy(effects)})
    # A reviewed typing's own triggers for the zone it makes ("triggers" on the zone effect): Gravity Domain's and World as
    # Canvas's Strength saves belong to a creature starting its turn in (or entering) the area, not to the moment of casting,
    # which is when the ability's top-level effects run (fight audit 2026-09-29).
    made = [(effect, trigger) for effect in stated_zones for trigger in effect.get("triggers") or [] if isinstance(trigger, dict)]
    from .terrain_patches import terrain_triggers

    own_harm = any({"enter", "start"} & set(trigger.get("on") or ("enter", "start")) for trigger in (*triggers, *(trigger for _, trigger in made)))
    for terrain_rule in terrain:
        if own_harm and (terrain_rule.get("enter_start") or {}).get("yields_to_ability"):
            continue  # Molten Terrain: a talent's own terrain damage or save replaces the base tick (45_magma.md)
        triggers.extend(terrain_triggers(row.source_definition_id, " / ".join(name.title() for name in names), terrain_rule))
    if wall:  # a wall hides or blocks by its own rule (combat/zones.py sync_walls, attack_mode)
        difficult, obscured = wall.get("difficult"), None
        terrain, names = [], []
        if wall.get("enter") and not triggers and effects:
            # Wind Wall's Strength save, Monsoon Wall's push: the ability's own effects on a creature entering it.
            # A typed row marked "deferred" waits for exactly this moment -- "a hostile creature that climbs or moves
            # across a panel takes Slashing damage equal to your Proficiency Bonus once per turn" (Blackglass
            # Rampart) -- so the wall's own enter trigger copies it without the deferral that skips it on casting
            # (combat/typed_executor.py, deferred rows); combat/ext/axes_execution.py and counterstrike.py do the same
            # when their later moment arrives. The activation itself still carries the deferred row and stays inert.
            triggers = [{"id": f"{row.source_definition_id}:wall", "name": mechanic.get("name"), "on": list(wall["enter"].get("on") or ["enter"]),
                         "who": wall["enter"].get("who") or "any",
                         "effects": [{**effect, "deferred": False} for effect in copy.deepcopy(effects)]}]
    keep = any(isinstance(effect, dict) and effect.get("type") == "zone" and effect.get("keep_inferred_triggers") for effect in typed.get("effects") or [])
    if made and not keep:  # Explicit timing replaces the source-text inference, which may also collect creation-time buffs
        # (ally buffs are not hostile turn-start payloads). A zone marked keep_inferred_triggers holds its own payload in its
        # triggers, so what else the ability carries keeps the inferred moment.
        triggers = [trigger for trigger in triggers if not trigger["id"].endswith(":own")]
    # What a zone effect tagged with a menu option gives the area is that option's part, live only while it is picked.
    option_parts = {id(effect): {"menu": effect["menu"], "option": effect["option"], "triggers": [],
                                 **{key: copy.deepcopy(effect[key]) for key in ("difficult", "obscured", "inside") if key in effect}}
                    for effect in stated_zones if effect.get("menu")}
    for index, (effect, trigger) in enumerate(made):
        (option_parts[id(effect)]["triggers"] if effect.get("menu") else triggers).append({"id": f"{row.source_definition_id}:zone{index}", "name": mechanic.get("name"), "on": list(trigger.get("on") or ["enter", "start"]),
                         **({"who": trigger["who"]} if "who" in trigger else {}),
                         "effects": copy.deepcopy(trigger.get("effects") or []),
                         **{key: copy.deepcopy(trigger[key]) for key in ("exchange", "strike_with", "per_round", "first_each_round", "first_entrant", "preselect", "spend_area", "once_per_creature", "requires_mark", "requires_kind", "within_ft", "while", "is", "all_areas", "exclude_owner", "voluntary") if key in trigger}})
    blocks = _area_blocks_for_cl(area, (typed.get("numbers") or {}).get("cl"))
    # The parts a choose-N menu's options give the area (combat/effect_eligibility.py zone_parts): the picked options' own rules for
    # who is inside, difficult ground, obscurement and enter/start effects.
    menu_parts = [*(copy.deepcopy(part) for effect in stated_zones for part in effect.get("menu_parts") or []), *option_parts.values()]
    if menu_parts:
        difficult = obscured = None  # its difficult ground and obscurement are the picked options' own, never the printed list's
    from . import zone_sources

    # Explicit point placement wins over a self-targeting activation. Some zones
    # originate from an external anchor even though their activation targets Self.
    self_centered = (ring or not wall) and (bool(area["centered_on_self"]) if "centered_on_self" in area
                                  else row.target_kind == "SELF")
    spec = {"name": mechanic.get("name"), "shape": area.get("shape") or "sphere", "size_ft": size,
            "source_profile": zone_sources.compile_profile(typed, mechanic, duration),
            **({"blocks": int(blocks)} if int(blocks or 1) > 1 else {}),
            **{key: area[key] for key in ("squares", "within", "include_origin") if key in area},
            **({"width_ft": area["width_ft"]} if area.get("width_ft") else {}),
            **({"reach_plus_ft": area["reach_plus_ft"]} if area.get("reach_plus_ft") else {}),
            **({"height_ft": area["height_ft"]} if area.get("height_ft") is not None else {}),
            **({"menu_parts": menu_parts} if menu_parts else {}),
            **({"wall": _wall_fields(wall)} if wall else {}),
            # A line or cone laid down at the aim point (Earthbind Line's 20-foot line placed up to 60 feet away)
            # stays laid down there when it is on the map (combat/zones.py _cells), and when it is re-centered.
            **({"placed": True} if area.get("placed") else {}),
            "centered_on_self": self_centered, "duration": dict(duration),
            **next(({"profile": copy.deepcopy(effect["profile"])} for effect in stated_zones
                    if isinstance(effect.get("profile"), dict)), {}),
            "terrain": names, "difficult": next((effect["difficult"] for effect in stated_zones
                if "difficult" in effect and not effect.get("menu")), difficult), "obscured": obscured,
            "color": next((row_["color"] for row_ in terrain if row_.get("color")), None) or rules.get("default_color"),
            # An area that is stated as following its owner says so in data, not by wording. The printed
            # shape carries the flag either on its stated zone effect ("aura centered on you") or on the
            # area itself when the row states the area without a zone effect (Ink Domain); the more
            # specific of the two wins. A typed emanation centered on its user is creature-anchored,
            # unlike an Aspect merely placed at the user's current square. Explicit false keeps
            # exceptions fixed (for example a field whose printed center remains fixed). A modifier's or option's row
            # comes after the ability's own and wins (an aura anchored to a place).
            # This general anchoring seam applies only to newly compiled zones; saved profiles
            # keep their recorded follows_owner value. The wording remains a legacy fallback.
            "follows_owner": next((bool(effect["follows_owner"]) for effect in reversed(stated_zones) if "follows_owner" in effect),
                                  bool(area["follows_owner"]) if "follows_owner" in area else
                                  bool(area.get("shape") == "emanation" and self_centered) or
                                  bool(re.search(r"\bmoves with you\b|\bcentered on you\b[^.]{0,40}\bmoves\b", text, re.I))),
            # "spreads around corners, and cannot extend through walls" (Darkness): it flows around a wall, never through
            # one (combat/typed_executor.py _spread); every other area stops at walls in a straight line.
            # Explicit reviewed geometry lets any typed area flow through connected
            # openings; the shared raster continues to block sealed barriers.
            # Typed only: every zone effect whose evidence says "spreads around corners"
            # carries spreads=true in its typed record.
            **({"spreads": True} if any(effect.get("spreads") is True for effect in stated_zones)
               else {}),
            "move_through": next((copy.deepcopy(effect["move_through"]) for effect in stated_zones if "move_through" in effect),
                next((row_["move_through"] for row_ in terrain if row_.get("move_through")), None) or (
                {"min_ft": int(_MOVE_ACROSS.search(text).group(1)),
                 "who": "hostile" if re.search(r"\bhostile\b|\benem(?:y|ies)\b", text, re.I) else "any",
                 "effects": copy.deepcopy(effects)}
                if effects and _MOVE_ACROSS.search(text) else None)),
            "visual": {**_zone_visual(mechanic, text, aspect_names, obscured, (left or {}).get("sentence")),
                       **({**({"material": wall["material"]} if wall.get("material") else {}), "wall": True, "darkness": wall.get("material") == "darkness"} if wall else {}),
                       **({"material": next(row_["material"] for row_ in terrain if row_.get("material"))} if any(row_.get("material") for row_ in terrain) else {})},
            "triggers": triggers,
            "inside": [copy.deepcopy(rule) for effect in stated_zones if not effect.get("menu") for rule in effect.get("inside") or []],
            **({"talents": carried} if (carried := [name for effect in stated_zones for name in effect.get("talents") or []]) else {})}
    # The zone record's general fields, copied once from the row's own zone effects. ``visual`` is
    # merged into the printed look; every other key is the record's own and absent keys change nothing.
    spec["visual"] = {**spec.get("visual", {}), **record.pop("visual", {})}
    if record.get("name"):  # a row that names its area ("Rain Weather") stays findable by the ability's own name
        spec["ability"] = spec["name"]
    return {**spec, **record}


def _event_zones(rows: list[dict[str, Any]], mechanics: dict[str, Any], aspect_names: dict[str, str], numbers: dict[str, Any]) -> None:
    """An area a Reaction, an event row or a choice leaves behind carries its compiled profile on its own zone effect."""
    for row in rows:
        for effect in list(_every_row([row.get("effects"), row.get("options")])):
            if effect.get("type") != "zone" or effect.get("zone_spec"):
                continue
            feature = str(row.get("feature_id") or "")
            mechanic = mechanics.get(feature.split("+")[0]) or {}
            made = ActionDefinition(source_definition_id=feature or "zone", display_name=str(row.get("name") or mechanic.get("name") or ""),
                                    owner_id="", economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF", range_ft=0,
                                    parameters={"typed": {"effects": [effect], "numbers": row.get("numbers") or numbers,
                                                          "duration": mechanic.get("duration") or {}, "source": feature}})
            if spec := _zone_spec(made, mechanic, aspect_names):
                effect["zone_spec"] = spec


def _bind_loadout_zone_profile(typed: dict[str, Any], spec: dict[str, Any],
                               actions: dict[str, ActionDefinition]) -> None:
    """Write a hit-time area's compiled profile on the loadout zone effect that delivers it.

    A loadout option keeps its own copy of the modifier's effects, made before ``_zone_spec``
    expands ``area.terrain``, so the expanded profile is written on that copy here, once. The
    variant's attack-level copy then goes back to its parent's (it must not create the area
    on declaration). No ability id and no per-ability flag is read: the typed selection and
    the effect rows decide it.
    """
    parent = actions.get(str(typed.get("variant_of")))
    selected = typed.get("attack_modifier_selected") or {}
    if parent is None or not selected:
        return
    parent_typed = parent.parameters.get("typed") or {}
    effects = list(_walk(typed.get("effects") or []))
    zone = next((effect for effect in effects if effect.get("type") == "zone" and effect.get("area")), None)
    if zone is None:
        return
    signature = {key: value for key, value in zone.items() if key != "zone_spec"}
    for group in parent_typed.get("attack_modifier_loadout") or []:
        choice = selected.get(group["id"])
        if choice is None or not any(
                child is zone for effect in effects if effect.get("source_modifier") == group["id"]
                for child in _walk([effect])):
            continue
        for option in group["options"]:
            if option["id"] != choice["option"]:
                continue
            for effect in _walk(option["effects"]):
                if effect.get("type") == "zone" and {key: value for key, value in effect.items() if key != "zone_spec"} == signature:
                    effect["zone_spec"] = spec
                    typed.pop("zone_spec", None)
                    if "zone_spec" in parent_typed:
                        typed["zone_spec"] = parent_typed["zone_spec"]
                    return


def _raised(row: ActionDefinition, typed: dict[str, Any], spec: dict[str, Any]) -> ActionDefinition:
    """An area as a wall: raised at a square in range, across the user's line to it (combat/zones.py wall_cells); by Qi that stays in
    the body, beside its user."""
    inward = bool(typed.get("inward_line"))
    typed = {**typed, "area": {"shape": "wall", "size_ft": spec["size_ft"], "thick_ft": spec["wall"].get("thick_ft", 5)},
             **({"inward_line": BESIDE} if inward else {})}
    return row.model_copy(update={"target_kind": "CELL", "range_ft": row.range_ft or (REACH if inward else 60), "radius_ft": 0,
                                  "parameters": {**row.parameters, "typed": typed}})


def _zone_abilities(actions: list[ActionDefinition], mechanics: dict[str, Any], owned: list[str], aspect_names: dict[str, str],
                    cost_of: Any, pool: str = "resource:core.qi") -> list[ActionDefinition]:
    """An ability that leaves an area on the map carries its zone (combat/zones.py); a talent that changes that area
    ("An Ashfall talent modifies an area created through Ashfall. Only one Ashfall talent normally modifies one Ashfall
    area": Soot in the Lungs, "a hostile creature entering Ashfall for the first time on a turn or starting its turn
    inside") is chosen before it is used -- "Shape Ashfall: Soot in the Lungs", a free choice that stays until changed
    (owner 2026-09-27) -- and paid for when the area is made (_zone_shapes, combat/zones.py _shaped).
    ``unoccupied: true`` uses the normal free-cell check for the anchor."""
    out: list[ActionDefinition] = []
    actions_by_id = {action.source_definition_id: action for action in actions}
    families: dict[str, dict[str, Any]] = {}
    reviewed_shapes = {effect["shape_spec"]["zone"] for key in owned for effect in (mechanics.get(key, {}).get("effects") or []) if effect.get("shape_spec")}
    shapes_for: dict[str, tuple[ActionDefinition, str, dict[str, Any], dict[str, Any]]] = {}
    reverse = next((price for k in owned if (price := (mechanics.get(k, {}).get("activation") or {}).get("reversible"))), None)
    # Ground-changing and wall talents are properties of the owned records, not of the zone
    # action being compiled: read each owned record's text once per compile instead of once per
    # (zone action x owned record) pair. That pair count was the whole compile time for the
    # all-records inventory sheet (and re-read terrain.json per pair), so its full pass never
    # finished. Built lazily on first use; the per-row skips below stay exactly as before.
    ground_by_id: dict[str, tuple[dict[str, Any], str, Any]] | None = None
    wall_talents: list[tuple[str, dict[str, Any], str]] | None = None
    existing_names: set[str] = set()
    for row in actions:
        typed = row.parameters.get("typed")
        mechanic = mechanics.get(str((typed or {}).get("option_of") or (typed or {}).get("source") or "")) if isinstance(typed, dict) else None
        spec = _zone_spec(row, mechanic, aspect_names) if mechanic and row.resolution_kind == "TYPED" and typed.get("weapon") is None and not typed.get("manual_zone") else None
        if spec is None:
            if mechanic and row.resolution_kind == "TYPED" and not typed.get("manual_zone"):  # one inside a choice or a save's branch
                _event_zones([{"feature_id": typed.get("option_of") or typed["source"], "name": row.display_name, **{k: typed.get(k) for k in ("effects", "numbers")}}],
                             mechanics, aspect_names, {})
            out.append(row)
            continue
        # ``manual_zone`` (combat/ext compile_actions) opts an action out of the
        # inferred area entirely: its plug-in creates, profiles and pays for its
        # own zone (Harvest Cultivator's Seeds and fields), so the generic
        # zone_spec path must not create a second one from the printed text.
        # Its presence is a plain flag, default-absent, and changes no other row.
        # General seam (owner 2026-10-13, Body as Center): an action
        # that was compiled with its own zone_spec (combat/ext
        # compile_actions) keeps those entries here, so a plug-in may
        # center an area on its caster, make it ride its owner, or
        # attach its own profile without a per-ability case in this
        # file. The compiled spec stays authoritative for shape, size
        # and triggers; only the plug-in's own keys survive.
        spec = {**spec, **((typed or {}).get("zone_spec") or {})}
        if reverse and row.economy.value in ("ACTION", "BONUS_ACTION") and any(
                part.get(field) in REVERSE for part in _every_row(spec) for field in DIRECTION_FIELDS):
            spec["reversible"] = reverse
        if spec.get("wall") and not spec["wall"].get("ring"):
            row = _raised(row, typed, spec)
            typed = row.parameters["typed"]
        name = str(mechanic.get("name") or "")
        if name:
            # A talent that changes the ground of this area ("Your Darkness becomes difficult terrain": Thick Darkness;
            # "Hostile creatures treat your Patrol Zone as difficult terrain": Steel Hedge) applies whenever it is used.
            if ground_by_id is None:
                ground_by_id = {}
                for owned_id in owned:
                    owned_row = mechanics.get(owned_id)
                    if not owned_row or owned_row.get("part_of") or (owned_row.get("activation") or {}).get("economy") in ("action", "bonus_action", "reaction"):
                        continue
                    owned_text = _texts(owned_row)
                    ground_by_id[owned_id] = (owned_row, owned_text, _left_terrain(owned_text))
            for linked_id, (linked, linked_text, ground) in ground_by_id.items():
                if linked_id == (typed.get("source") or ""):
                    continue
                change = linked.get("modifier") or {}
                stated = None if change.get("optional") or name not in (change.get("targets") or []) else next(
                    (effect["difficult"] for effect in change.get("effects") or [] if effect.get("type") == "zone" and effect.get("difficult")), None)
                if stated or ground and re.search(rf"\b{re.escape(name)}\b", linked_text, re.I) and re.search(r"difficult terrain|rubble|crater", ground["sentence"], re.I):
                    spec = {**spec, "difficult": spec.get("difficult") or stated or ("hostile" if ground["hostile"] else "all"),
                            "modified_by": [*spec.get("modified_by", []), linked.get("name")]}
                    barred = _barred_actions(_rules_text().get(linked_id) or linked_text)  # the printed text: a reviewed typing may drop the rider
                    if barred:  # Thick Darkness: "Creatures inside ... cannot take the Dash or Disengage actions"
                        spec = {**spec, "inside": [*(spec.get("inside") or []), {
                            "id": linked_id, "name": linked.get("name"), "who": "any", "muffles": False,
                            "rule": {f"no_{word}": True for word in barred},
                            "reading": f"Cannot take the {' or '.join(word.title() for word in barred)} action{'s' if len(barred) > 1 else ''}."}]}
        if name and ("#" not in row.source_definition_id.split(".")[-1] or typed.get("option_of") in reviewed_shapes):
            family = str(typed.get("option_of") or mechanic.get("mechanic_id") or typed.get("source") or "")
            if family not in families:
                families[family] = _zone_shapes(name, family, mechanics, owned, typed, row, cost_of, pool)
            shaping = families[family]
            if shaping["shapes"]:
                spec = {**spec, "family": family, "shapes": shaping["shapes"], "pair": shaping["pair"], "default_shape": shaping["default"]}
                if family not in shapes_for or (shapes_for[family][2].get("variant_of") and not typed.get("variant_of")):
                    shapes_for[family] = (row, name, typed, shaping)  # listed under the plain ability, not an augmented one
        if typed.get("variant_of") and typed.get("attack_modifier_selected"):
            _bind_loadout_zone_profile(typed, spec, actions_by_id)
        from .rider_value import AREA_PRICE
        value = AREA_PRICE + sum(_expected_damage(trigger["effects"], typed.get("numbers") or {}, source=row.source_definition_id) for trigger in spec["triggers"])
        value += sum(_expected_damage(trigger["effects"], typed.get("numbers") or {}, source=row.source_definition_id)
                     for talent in spec.get("default_shape") or [] for trigger in spec["shapes"][talent]["triggers"])
        base = row.model_copy(update={"parameters": {**row.parameters, "typed": {**typed, "zone_spec": spec},
                                                     **({"cell_placement": {}} if spec.get("unoccupied") else {}),
                                                     "expected_damage": max(int(row.parameters.get("expected_damage") or 0), value), "inert": False}})
        out.append(base)
        if (spec.get("profile") or {}).get("release"):
            from .keyed_fields import release_action
            out.append(release_action(base, spec["profile"]))
        if not name or "#" in row.source_definition_id.split(".")[-1]:
            continue
        pb = published_total((typed.get("numbers") or {}).get("pb"), default=2)
        if wall_talents is None:
            # Only owned records actually naming a wall in terrain.json can shape an area as a
            # wall, so only those are candidates; _wall_rule re-reads that file per call.
            from .zones import terrain_rules
            wall_names = {str(key).strip().lower() for key in (terrain_rules().get("walls") or {})}
            wall_talents = []
            for owned_id in owned:
                owned_row = mechanics.get(owned_id)
                if not owned_row or str(owned_row.get("name") or "").strip().lower() not in wall_names:
                    continue
                wall_talents.append((owned_id, owned_row, _texts(owned_row)))
            existing_names = {other.display_name for other in actions}
        for linked_id, linked, linked_text in wall_talents if not spec.get("wall") else []:
            # A talent that shapes this area as a wall ("When you create Smoke Veil ... a wall": Wall of Smoke) is one
            # more way to use it, "Smoke Veil + Wall of Smoke", unless the modifiers already made that choice.
            wall = _wall_rule([linked.get("name")], pb, int((typed.get("numbers") or {}).get("cl") or 1))
            label = f"{row.display_name} + {linked.get('name')}"
            if not wall or not re.search(rf"\b{re.escape(name)}\b", linked_text, re.I) or label in existing_names:
                continue
            size = int(wall["length_ft"])
            wall_spec = {**spec, "shape": "wall", "size_ft": size, "centered_on_self": False, "difficult": wall.get("difficult"), "obscured": None,
                         "terrain": [], "move_through": None, "wall": _wall_fields(wall),
                         "visual": {**spec["visual"], "material": wall["material"], "wall": True, "darkness": wall["material"] == "darkness"}}
            out.append(_raised(base, {**base.parameters["typed"], "zone_spec": wall_spec}, wall_spec).model_copy(update={
                "source_definition_id": f"{row.source_definition_id}+{hashlib.sha256(linked_id.encode()).hexdigest()[:8]}",
                "display_name": label}))
    # One free choice per kind of area: which of its talents the next one carries (owner 2026-09-27; combat/zones.py _shaped).
    # A "Darkness + Numbing Darkness" for every talent, augment and pairing would be dozens of abilities, each aimed at
    # every square in range.
    for family, (row, name, typed, shaping) in shapes_for.items():
        # The character's own short id ("action:typed.<short>.<ability>"): [2] was the ability, so two Darkness users in
        # one fight had the same "Shape Darkness" ids (TYPED_ACTION_ID_COLLISION, Mo Anbo 2026-09-29).
        short = row.source_definition_id.split(".")[1]
        options = [[], *[[talent] for talent in shaping["shapes"]]]
        pair = shaping["pair"]
        if pair and (pair.get("any") or pair.get("while")):  # Layered Bouquet: any two different talents
            names_ = list(shaping["shapes"])
            options += [[first, second] for index, first in enumerate(names_) for second in names_[index + 1:]]
        elif pair:
            options += [[pair["with"], talent] for talent in shaping["shapes"] if talent != pair["with"]]
        for talents in options:
            label = " + ".join(shaping["shapes"][talent]["name"] for talent in talents) or f"plain {name}"
            need = zone_shape_costs({"shapes": shaping["shapes"], "pair": pair}, talents)
            key = hashlib.sha256(("|".join(talents) or "plain").encode()).hexdigest()[:8]
            rows = [shaping["shapes"][talent] for talent in talents]
            summary = _shape_summary(rows)
            out.append(ActionDefinition(
                source_definition_id=f"action:typed.{short}.shape.{hashlib.sha256(family.encode()).hexdigest()[:8]}.{key}",
                display_name=f"Shape {name}: {label}", owner_id=row.owner_id, economy=EconomyKind.NONE, resolution_kind="TYPED",
                target_kind="SELF",
                parameters={"typed": {"effects": [{"type": "shape_zone", "zone": family, "zone_name": name, "talents": talents, "label": label}]},
                            "expected_damage": 0, "player_only": True, "setting_only": True, "zone_shape": family, "zone_name": name, "shape_talents": talents,
                            "shape_label": label, "shape_costs": need, "shape_default": talents == shaping["default"],
                            "shape_of": row.source_definition_id, "shape_summary": summary}))
    return out


def _shape_summary(rows: list[dict[str, Any]]) -> str:
    """What the chosen talents do, in a few words for the sheet ("Enter/start: CON save; Inside: Disadvantage on STR/DEX/CON
    saves & checks"); the rules text is on hover."""
    moments = {"enter": "enter", "start": "start", "traverse": "move through", "leave": "leave"}
    parts = []
    for row in rows:
        for trigger in row["triggers"]:
            saves = sorted({f"{str(effect.get('ability') or '').upper()} save" for effect in trigger["effects"] if effect.get("type") == "save"})
            parts.append(f"{' or '.join(moments.get(on, on) for on in trigger['on']).capitalize().replace(' or starting a turn in it', '/start')}: "
                         f"{' or '.join(saves) or 'an effect'}")
        for rule in row["inside"]:
            modes: dict[str, list[str]] = {}
            for code, mode in (rule["rule"].get("save_mode") or {}).items():
                modes.setdefault(mode, []).append(code)
            checks = bool(rule["rule"].get("check_mode"))
            text = [f"{mode.title()} on {'/'.join(codes)} saves{' & checks' if checks else ''}" for mode, codes in modes.items()]
            if rule.get("muffles"):
                text.append("sound dimmed")
            if rule.get("modifiers"):
                for change in rule["modifiers"]:
                    if change["field"] == "armor_class":
                        text.append(f"Allies gain {change['value']:+d} AC")
            if rule["rule"].get("away_extra_ft"):
                text.append(f"Moving away costs enemies {rule['rule']['away_extra_ft']} extra feet per square")
            parts.append("Inside: " + ("; ".join(text) or rule["reading"].rstrip(".")))
    return "; ".join(parts)


def zone_shape_costs(spec: dict[str, Any], talents: list[str]) -> dict[str, int]:
    from .zones import shape_costs

    return shape_costs(spec, talents)


@lru_cache(maxsize=None)
def _typed_limits(authority: Path) -> dict[str, Any]:
    return {mid: row.get("use_limit") for mid, row in rule_json(authority)["mechanics"].items()}


@lru_cache(maxsize=None)
def _typed_tags(authority: Path) -> dict[str, list[str]]:
    """Typed category tags by mechanic id from the typed authority.

    The printed heading tags they were read from are gone in the Bible text (a group heading
    stands where the record's own heading stood), so the augment gate reads the tags the
    record was typed with; records typed before tags were carried keep the heading fallback
    in ``_talent_tags``.
    """
    return {mid: [str(tag).strip() for tag in row["tags"] if str(tag).strip()]
            for mid, row in rule_json(authority)["mechanics"].items() if row.get("tags")}


def _rules_text() -> dict[str, str]:
    """The owner's printed rules text, through the same seam as the option and tooltip text (combat/status_text.printed_rules).
    A reviewed test copy of the printed text therefore reaches the compiler's heading tags as well (RW172 F1R Darkness)."""
    from . import status_text
    return status_text.printed_rules()


_BUILD_CHOICE = re.compile(r"^(When you learn |When you (?:first )?gain the \w[\w -]* aspect, (?:choose|gain proficiency)|At (?:each listed CL|CL\d+), choose one|Choose one |When you enter [^.]{0,60}Realm[^.]*\.[^.]*\bChoose one)")
# Talents the compiler runs in its own code rather than through typed effects (the weapon pairing above).
HANDLED_IN_CODE = frozenset({"TAL_DUAL_WIELDING_GREATER_BLADES", "TAL_DUAL_WIELDING_AMBIDEXTERITY", "TAL_DUAL_WIELDING_PAIRED_RHYTHM",
                             "tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#synchronous_accuracy", "tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#following_strike", "TAL_DUAL_WIELDING_TANDEM_OFFENSIVE",
                             "TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING"})
FEATURE_STATUS = Path(__file__).resolve().parent / "rules" / "feature_status.json"


@lru_cache(maxsize=None)
def feature_status() -> dict[str, dict[str, str]]:
    """combat/rules/feature_status.json: features that are not fight mechanics, and why; every
    combat/rules/feature_status.d/*.json merged in."""
    data = dict(json.loads(FEATURE_STATUS.read_text(encoding="utf-8"))["features"])
    for path in sorted((FEATURE_STATUS.parent / "feature_status.d").glob("*.json")):
        data.update(json.loads(path.read_text(encoding="utf-8")).get("features") or {})
    return data


def _sorted_skipped(skipped: dict[str, list[str]], actions: list[ActionDefinition], owned: list[str], mechanics: dict[str, Any],
                    items: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The sheet's "not automated yet" lists, kept honest:
    an area talent the fight runs as a shape of its area (Numbing Darkness), and Clearsight, are not skipped; a choice
    made when the character is built (a Subpath, an Ability Score Improvement, an Aspect's Training grants) is listed as
    "build" -- its result is already in the build; a ritual, and a complete treasure that does nothing in a fight, is
    "outside" fights."""
    shaped = {str(shape.get("name")) for row in actions for shape in ((((row.parameters or {}).get("typed") or {}).get("zone_spec") or {}).get("shapes") or {}).values()
              if shape.get("triggers") or shape.get("inside") or shape.get("move_through") or shape.get("difficult")}
    shaped |= {str(mechanics[mid].get("name")) for mid in owned if mid in mechanics
               and re.search(r"immune to negative effects (?:created by|of) your", _rules_text().get(mid) or "", re.I)}
    shaped |= {str(mechanics[mid].get("name")) for mid in owned if mid in mechanics and mid in HANDLED_IN_CODE}
    # What it says is part of the abilities it adds to, or already in the character's numbers and choices.
    told = {str(row.get("name")) for row in map(mechanics.get, owned) if row
               and not (row.get("effects") or row.get("options"))}
    # One of the choices another ability offers (Cushion the Blow, of Counterpressure).
    told |= {str(option.get("label")) for row in map(mechanics.get, owned) if row for option in row.get("options") or []}
    # A weapon's material or enchantment has no button or modifier of its own: it is in the weapon's attack.
    shaped |= {str(mechanics[mid].get("name")) for mid in owned if mid in mechanics
               and (mechanics[mid].get("weapon_hits") or mechanics[mid].get("item_profile"))}
    # A treasure that raises an ability score is in the score.
    shaped |= {str(item["name"]) for item in items if item.get("ability_enhancement")}
    # An ability whose whole effect is the area it leaves (Darkness) has no typed effects but runs as a zone.
    shaped |= {str((mechanics.get(str(typed.get("option_of") or typed.get("source") or "")) or {}).get("name"))
               for row in actions for typed in [((row.parameters or {}).get("typed") or {})] if typed.get("zone_spec")}
    listed = feature_status()
    labels: dict[str, str] = {}  # name -> status, from the owner-editable file first
    for mid in owned:
        if mid in mechanics and mid in listed:
            labels.setdefault(str(mechanics[mid].get("name")), str(listed[mid].get("status") or ""))
    for mid in owned:
        if mid in mechanics:
            name = str(mechanics[mid].get("name"))
            if _BUILD_CHOICE.match(_gm_text(mid, 400)):
                labels.setdefault(name, "build")
            elif (mechanics[mid].get("activation") or {}).get("economy") == "ritual" \
                    or mechanics[mid].get("kind") == "treasure":
                labels.setdefault(name, "outside")
    out = {**skipped}
    sorted_out: dict[str, list[str]] = {"build": [], "outside": [], "definition": [], "table": []}
    for kind in ("passive", "reaction", "not_typed"):
        kept = []
        for name in skipped.get(kind) or []:
            status = labels.get(name)
            if name in shaped or status == "applied":
                continue
            if status in sorted_out:
                sorted_out[status].append(name)
            elif name not in told:
                kept.append(name)
        out[kind] = kept
    return {**out, **sorted_out}


def _gm_text(mechanic_id: str, limit: int = 420) -> str:
    """An ability's printed text without its heading, shortened for a log line."""
    lines = str(_rules_text().get(mechanic_id) or "").splitlines()
    while lines and (not lines[0].strip() or lines[0].lstrip().startswith("#")):
        lines.pop(0)
    text = " ".join(" ".join(lines).replace("*", "").replace("#", "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _talent_tags(mechanic_id: str, mechanic: dict[str, Any] | None = None) -> list[str]:
    """The kinds a talent belongs to ("### Numbing Darkness - Darkness"; "Shadow Tag - Darkness, Meld").

    The typed record's tags are the same exact-heading families, carried as catalog metadata, so they survive a
    redacted printed text (the public export) and an owner edit that rewrites the heading. Fall back to reading the
    heading only for records typed before tags were carried.
    """
    tags = [str(tag).strip() for tag in (mechanic or {}).get("tags") or [] if str(tag).strip()]
    if tags:
        return tags
    head = (_rules_text().get(mechanic_id) or "").split("\n", 1)[0]
    match = re.match(r"#+\s*(.+?)\s+-\s+(.+)$", head.strip())
    return [tag.strip() for tag in match.group(2).split(",")] if match else []


def _one_per(mechanic_id: str, mechanic: dict[str, Any]) -> str | None:
    """The category in this talent's printed heading of which only one applies to one use (Flowing River's Response
    talents; combat/rules/talent_categories.json)."""
    table = globals().get("_TALENT_CATEGORIES")
    if table is None:
        path = Path(__file__).resolve().parent / "rules" / "talent_categories.json"
        table = globals()["_TALENT_CATEGORIES"] = json.loads(path.read_text(encoding="utf-8"))["one_per"]
    tags = {tag.lower() for tag in table.get(str(mechanic.get("aspect_id") or "")) or []}
    return next((tag for tag in _talent_tags(mechanic_id, mechanic) if tag.lower() in tags), None) if tags else None


def _inside_rules(linked_id: str, linked: dict[str, Any]) -> list[dict[str, Any]]:
    """What an area talent does to creatures while they are inside ("Creatures inside your Darkness have Disadvantage on
    Strength, Dexterity, and Constitution ability checks and saving throws"; Pure Darkness's dimmed sound)."""
    rule: dict[str, Any] = {}
    muffles, readings = False, []
    for effect in _walk(linked.get("effects") or []):
        if effect.get("applies_to") != "creatures_in_area" or effect.get("type") not in ("advantage", "disadvantage"):
            continue
        from .roll_mode_semantics import require_roll_target

        roll = require_roll_target(effect, linked_id)
        inside = (roll or {}).get("inside") or {}
        if inside.get("exclude"):
            continue
        mode = str(effect["type"]).upper()
        if inside.get("saves"):
            rule.setdefault("save_mode", {}).update({code: mode for code in inside["saves"]})
        if inside.get("checks"):
            rule.setdefault("check_mode", {}).update({code: mode for code in inside["checks"]})
        if inside.get("muffles"):
            muffles = True
        readings.append(str(effect.get("evidence") or effect.get("on") or ""))
    if not rule and not muffles:
        return []
    return [{"id": linked_id, "name": linked.get("name"), "who": "any", "rule": rule, "muffles": muffles, "reading": " ".join(readings)}]


# What a printed clause spends, requires or scales with is not what the area does to the creatures standing in it --
_NOT_A_CLAUSE = re.compile(r"^(?:#{1,6}\s|\*?\*?(?:Prerequisite|Requirement|Cost|Duration|Tags?|Tag|Note|Time|Action Type|"
                           r"Timing Detail|Type|Available At|Trigger|Range|Target|Effect|Size|AC|Hit Points|Attack or Save|"
                           r"Cultivation Level|Damage)\b|\s*\|)", re.I)
# A list label ("Inside the area:", "Allies") rather than a clause: the clauses under it are what the player reads.
_CLAUSE_LEAD = re.compile(r":$")
# The outcome half of a check the print already speaks for elsewhere ("Failed Check: Fall Prone." answers a rolled
# check whose own sentence the table shows), so it is not shown twice and never shown on its own.
_CLAUSE_OUTCOME = re.compile(r"^(?:(?:Failed|Successful|Unsuccessful|Success|Failure)\b[^.:]{0,30}:|On (?:a|an) (?:success|failure)\b)", re.I)
# A paid second copy of the talent, not a standing rule about the creatures inside it ("Augment - 1 CP: ...",
# "If you purchase Disorienting Darkness a second time, gain both augments below"): the paid option and the "If no
# other legal target exists" sentences that finish it are the buyer's business, not the area's.
_CLAUSE_PURCHASE = re.compile(r"^(?:Augment\b|If you (?:purchase|buy)\b|You (?:purchase|buy)\b)", re.I)
# A conditional that continues the dropped clause before it ("If no other legal target exists, the action is
# unaffected"), never a rule of its own.
_CLAUSE_CONTINUES = re.compile(r"^If\b", re.I)
_CLAUSE_VERB = re.compile(r"\b(?:is|are|was|were|be|become[sd]?|gain[sd]?|lose[sd]?|cannot|may|must|has|have|do|does|will|"
                          r"would|can|deal[sd]?|take[sd]?|make[sd]?|suffer[sd]?|fail[sd]?|succeed[sd]?|move[sd]?|attack[sd]?|"
                          r"enter[sd]?|start[sd]?|begin[s]?|end[s]?|reduces?|reduced|halves?|halved|doubled|instead|"
                          r"creatures?|allies?|enemies?|targets?|anyone|each|every|any|while|when|whenever|as long as)\b", re.I)
# A note about a second way of using the talent, not a rule about the creatures in the area (Shadow Tag on a Darkness
# card: "As a Meld talent, apply the same effect directly to one creature."). Keys on the printed form every talent
# uses, never on a talent id.
_NOT_AN_AREA_RULE = re.compile(r"^As an?\s[\w\s]{0,20}talent,", re.I)
_MIN_CLAUSE_CHARS = 12      # shorter than this is a fragment, not something a player can act on
_MIN_COVERED_CHARS = 20     # a carried fragment this long is evidence the print has already been spoken for


def _plain_clause(text: str) -> str:
    """A printed clause as the player reads it: no markdown, no list bullet, no doubled spaces."""
    clause = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", str(text or ""))
    return " ".join(clause.replace("*", "").replace("#", "").replace("`", "").split())


def _carried_clauses(linked_id: str, linked: dict[str, Any]) -> list[str]:
    """What a creature standing in the area is already shown by the area's own standing rules, in the fight's own words,
    so the leftover printed clauses are only the ones with no other place to appear.

    Only the standing surfaces count: the mechanical inside rows the zone card reads, and the ground rule it turns into
    ``trigger_profile["difficult"]``. The evidence of an effect that only ever fires as a trigger rider is deliberately
    NOT subtracted -- that is a ruling shown at the moment the trigger fires, not a rule the card tells a standing
    creature about. Subtracting it anyway was how Calming Perfume's "A hostile creature inside has Disadvantage on
    Charisma (Intimidation) checks" came off the card while appearing on no surface the player is shown (MMX114
    independent review, finding 2).
    """
    texts = [str(row.get("reading") or "") for row in _inside_rules(linked_id, linked)]
    texts += [str((_left_terrain(_texts(linked)) or {}).get("sentence") or "")]
    return [" ".join(part.split()).lower() for text in texts for part in re.split(r"(?<=[.;])\s+|\n", text)
            if len(" ".join(part.split())) >= _MIN_COVERED_CHARS]


def _already_carried(clause: str, carried: list[str]) -> bool:
    """Whether the fight already says this clause in its own words, so the leftover printed clauses are only the ones
    with no other place to appear."""
    plain = clause.lower()
    return plain in carried or any(fragment in plain for fragment in carried)


def _readable_clauses(block: str) -> list[list[tuple[str, bool]]]:
    """The printed clauses of one block, grouped by the printed line they are printed on, each readable on its own and
    paired with whether it is an outcome clause.

    A printed line is one rule, so a sentence that spells out the consequence of a check never leaves the line the check
    is on (Disorienting Darkness: "Failed Save: Roll 1d8 ... 1 is the intended direction; 2-8 rotate clockwise ... The
    creature moves as though the rolled direction were its intended route."). Grouping by line is what lets the caller
    show that whole conditional rule together, or not at all, rather than showing a bare continuation of a roll the
    player was never told happened. A bare list label ("Inside the area:", "Allies") becomes the lead-in of the clauses
    beneath it instead of an orphan fragment the player would never see.
    """
    out: list[list[tuple[str, bool]]] = []
    lead = ""
    for line in block.split("\n"):
        group: list[tuple[str, bool]] = []
        for unit in re.split(r"(?<=[.;])\s+", line):
            clause = _plain_clause(unit)
            if not clause or _NOT_A_CLAUSE.match(clause) or _NOT_AN_AREA_RULE.match(clause):
                continue
            if _CLAUSE_LEAD.search(clause) or (len(clause.split()) <= 2 and not _CLAUSE_VERB.search(clause)):
                lead = clause
                continue
            outcome = bool(_CLAUSE_OUTCOME.match(clause) or _CLAUSE_PURCHASE.match(clause))
            group.append((f"{lead} {clause}" if lead and not outcome else clause, outcome))
        if group:
            out.append(group)
    return out


def _inside_clauses(linked_id: str, linked: dict[str, Any], name: str) -> list[str]:
    """The printed clauses of an area talent that say what it does to creatures while they are inside, minus the ones
    the table already shows elsewhere (fight audit 2026-10-04, HUNT118 #1: Pure Darkness's "Darkvision is reduced to
    5 feet" and "all other senses ... reduced by half" were in no player text at all).

    General by construction, and keyed on no ability: a printed block under one heading is an inside-clause block when
    any clause in it puts a creature in the area ("inside your Darkness", "Inside the area", "in the Fragrance"), and
    every clause of that block counts. Scoping to the whole block rather than the single sentence is what catches the
    continuation that never repeats the word ("Darkvision is reduced to 5 feet inside your Darkness. / All other senses
    ... reduced by half."). A conditional rule is shown whole or not at all: a "Failed Save: ..." line whose consequence
    is new to the card is shown with its condition, never as the bare continuation of a roll the player was never told
    happened. This is text only: it never adds an effect, a condition or a save.
    """
    printed = str(_rules_text().get(linked_id) or "")
    body = "\n".join(line for line in printed.splitlines() if not re.match(r"^\s*#{1,6}\s", line))
    marker = re.compile(rf"\b(?:inside|within)\b|\b(?:in|within|through(?:out)?)\s+(?:the|your|this|that|an?)\s+{re.escape(name)}\b", re.I)
    carried = _carried_clauses(linked_id, linked)
    out: list[str] = []
    for block in re.split(r"\n\s*\n", body):
        if not marker.search(block):
            continue
        kept: list[str] = []
        # A paid option is the buyer's business, not the area's, and neither is the "If no other legal target exists"
        # sentence that finishes one; it stays open until a line is actually shown.
        purchase_gap = False
        for group in _readable_clauses(block):
            head = group[0][0]
            if _CLAUSE_PURCHASE.match(head):
                purchase_gap = True
                continue
            if purchase_gap and _CLAUSE_CONTINUES.match(head):
                continue
            survivors = [clause for clause, _outcome in group
                         if len(clause) >= _MIN_CLAUSE_CHARS and not _barred_actions(clause)
                         and not _already_carried(clause, carried)]
            if not survivors:
                continue
            if survivors[0] != head and _CLAUSE_OUTCOME.match(head) and len(head) >= _MIN_CLAUSE_CHARS \
                    and not _barred_actions(head) and not _already_carried(head, carried):
                survivors.insert(0, head)
            kept.append(" ".join(survivors))
            purchase_gap = False
        text = " ".join(kept).strip()
        if text:
            out.append(text)
    return out


def _dedupe_saves(effects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One save per ability and outcome (a talent typed twice: Snagging Darkness's Dexterity save for Restrained)."""
    out, seen = [], set()
    for effect in effects:
        if effect.get("type") == "save":
            key = (str(effect.get("ability") or "").lower(),
                   tuple(sorted(str(row.get("condition") or row.get("type")) for row in effect.get("on_fail") or [] if isinstance(row, dict))))
            if key in seen:
                continue
            seen.add(key)
        out.append(effect)
    return out


def _zone_shapes(name: str, family: str, mechanics: dict[str, Any], owned: list[str], typed: dict[str, Any], row: ActionDefinition,
                 cost_of: Any, pool: str) -> dict[str, Any]:
    """The talents that change an area of this kind: an
    owned talent printed as one ("### Numbing Darkness - Darkness"), or one whose trigger names the area ("a hostile
    creature entering Ashfall": Soot in the Lungs). Each carries what it does to a creature entering or starting its turn
    inside, and what it does while a creature stays inside. An owned augment whose reviewed row carries ``zone_pair`` for
    this area makes the pairs, by id and never from printed text: {"zone": <this area's id>, "with": <the talent that must
    be one of the two>} or {"zone": ..., "any": true} (any two different ones); what it adds to the price is the row's own
    typed cost (``_talent_costs``). The default -- what an area carries until its user chooses, and what the AI's carries
    -- is the talent that does the most damage (else the first), a free one first (paid when the area is made; left off if it can't be)."""
    from .typed_amounts import by_cl

    pattern = re.compile(rf"\b{re.escape(name)}\b", re.I)
    shapes: dict[str, Any] = {}
    pair = any_pair_while = None
    # One printed-rules map for the whole scan: rebuilding it per owned record re-wraps the
    # multi-megabyte rules text for every candidate of every area family.
    rules_text = _rules_text()
    for linked_id in owned:
        linked = mechanics.get(linked_id)
        if not linked or linked_id == family or str(linked.get("name") or "").lower() == name.lower():  # the area itself
            continue
        if (linked.get("modifier") or {}).get("effects"):
            continue  # "Ashfall + Soot in the Lungs" is its own way to use the area, so it is no shape to pick as well
        rule = linked.get("zone_pair") or {}
        if rule.get("zone") == family and rule.get("while"):
            any_pair_while = str(rule["while"])
            continue
        if (linked.get("activation") or {}).get("economy") in ("action", "bonus_action", "reaction"):
            continue
        if rule.get("zone") == family:
            costs = [list(cost) for cost in _talent_costs(linked_id, linked, row, cost_of, pool)]
            pair = {"via": linked_id, "any": True, "costs": costs} if rule.get("any") else \
                {"with": str(rule.get("with") or ""), "via": linked_id, "costs": costs}
            continue
        text = rules_text.get(linked_id) or ""
        tags = _talent_tags(linked_id, linked)
        trigger_text = " ".join([str((linked.get("activation") or {}).get("trigger") or ""),
                                 *([str(line) for line in linked.get("description") or []] if isinstance(linked.get("description"), list) else [])])
        tagged = any(tag.lower() in (name.lower(), f"{name.lower()} talent") for tag in tags)
        # The printed heading is the first tag; the structured name carries the same signal:
        # "Fearful Darkness" is a Darkness talent (its record's name ends in the area).
        named = re.search(rf"\b{re.escape(name)}$", str(linked.get("name") or "").strip(), re.I) is not None
        # With the heading redacted, the typed effects still say what the talent does inside the area ("Creatures inside your
        # Darkness have Disadvantage": creatures_in_area), so a talent named for this area with such an effect is one too.
        if named and any(isinstance(effect, dict) and effect.get("applies_to") == "creatures_in_area" for effect in linked.get("effects") or []):
            tagged = True
        # A reviewed shape may state distinct recipient scopes and moments, and names the area it belongs to.
        explicit = [effect["shape_spec"] for effect in linked.get("effects") or []
                    if effect.get("type") == "zone" and (effect.get("shape_spec") or {}).get("zone") == family]
        if explicit:
            tagged = True
        if not tagged and not named and not pattern.search(trigger_text):
            continue
        if "Augment" in tags:
            continue  # Greater Darkness and the like change the area itself (the ability's own augmented versions)
        body = text.split("\n", 1)[1] if "\n" in text else ""
        moments = [moment for moment, rule in (("enter", _ENTER), ("start", _START)) if rule.search(trigger_text)] or \
            ([moment for moment, rule in (("enter", _ENTER), ("start", _START)) if rule.search(body)] if tagged else [])
        effects = _dedupe_saves([effect for effect in linked.get("effects") or [] if effect.get("applies_to") != "creatures_in_area"
                                 or effect.get("type") not in ("advantage", "disadvantage")])
        triggers = []
        if moments and effects:
            triggers = [{"id": linked_id, "name": linked.get("name"), "on": moments,
                         "who": trigger_who(effects),
                         "effects": copy.deepcopy(effects),
                         # Hungry Darkness: "may take this damage only once per round" (combat/zones.py _run)
                         **({"per_round": True} if re.search(r"only once per round", text, re.I) else {})}]
        inside = _inside_rules(linked_id, linked)
        # A talent that fills the area so it hides ("the space is Lightly Obscured": Fragrant Veil; docket 2026-09-28).
        veil = "heavy" if re.search(r"\bheavily obscured\b", body, re.I) else "light" if re.search(r"\blightly obscured\b", body, re.I) else None
        if not tagged and not triggers:  # a name-only match is a shape only if it has a printed-or-structured trigger (Greater Darkness: none)
            continue
        # What moving through the area does (Shadow Slick: "attempts to move more than half its Speed through the area");
        # typed as a "move_through" effect (combat/zones.py on_moved).
        through = next((copy.deepcopy(effect) for effect in linked.get("effects") or [] if isinstance(effect, dict) and effect.get("type") == "move_through"), None)
        clauses = _inside_clauses(linked_id, linked, name)
        shapes[linked_id] = {"name": linked.get("name"), "triggers": triggers, "inside": inside,
                             "costs": [list(cost) for cost in _talent_costs(linked_id, linked, row, cost_of, pool)],
                             **({"inside_text": clauses} if clauses else {}),
                             **({"obscured": veil} if veil else {}), **({"move_through": through} if through else {})}
        # Keep the talent's compiled name/cost; snapshot its explicit runtime contract
        # instead of inferring one trigger from several unrelated prose clauses.
        if len(explicit) == 1:
            shapes[linked_id]["reviewed"] = True
            for key in ("triggers", "inside", "obscured", "difficult"):
                if key in explicit[0]:
                    value = copy.deepcopy(explicit[0][key])
                    for change in [change for rule in value for change in rule.get("modifiers") or []] if key == "inside" else []:
                        change["value"] = by_cl(change.pop("value_by_cl", None), typed.get("numbers") or {}, change.get("value"))
                    shapes[linked_id][key] = value
    if pair and not pair.get("any") and pair["with"] not in shapes:
        pair = None  # the talent it needs is not one this character's area can carry
    if any_pair_while:
        pair = {**(pair or {}), "while": any_pair_while}
    numbers = typed.get("numbers") or {}
    worth = lambda talent: sum(_expected_damage(trigger["effects"], numbers, source=talent) for trigger in shapes[talent]["triggers"])  # noqa: E731
    firing = [talent for talent, shape in shapes.items() if shape["triggers"]] or list(shapes)
    best = max([talent for talent in firing if not shapes[talent]["costs"]] or firing, key=worth, default=None)
    return {"shapes": shapes, "pair": pair, "default": [best] if best else []}


def _talent_costs(linked_id: str, linked: dict[str, Any], row: ActionDefinition, cost_of: Any, pool: str) -> list[tuple[str, int]]:
    costs = [tuple(cost) for cost in cost_of(linked_id, row.source_definition_id)]
    extra = int(((linked.get("modifier") or {}).get("extra_cp")) or 0)
    if not costs and extra:
        costs = [(pool, extra)]
    return [(str(resource), int(amount)) for resource, amount in costs if int(amount)]


def unarmed_strike_weapon(strength: int) -> dict[str, Any]:
    """The 2024 Unarmed Strike's damage: 1 + Strength modifier Bludgeoning, no die (a nominal die with a fixed total, never
    below 0). One payload for every plain unarmed strike: the basic action below, the opportunity attack without a melee
    weapon, a weapon-delivered Strike technique with no fitting weapon, and combat/ext/objects.py's unarmed attack on an
    object. The sealed roller deals ``fixed_damage`` plus
    the die's modifier, so Strength is counted once, in ``fixed_damage`` (hunt 53: a modifier of Strength here dealt
    1 + twice Strength); later damage bonuses add to the modifier as usual."""
    return {"ability_modifier": strength, "damage": {"count": 1, "sides": 2, "modifier": 0}, "fixed_damage": max(0, 1 + strength),
            "damage_type": "BLUDGEONING", "damage_types": ["BLUDGEONING"]}


def _opportunity_attack(actions: list[ActionDefinition], short: str, actor_id: str, numbers: dict[str, int], pb: int,
                        mods: dict[str, int]) -> ActionDefinition:
    """Owner 2026-09-26: Factory fighters make opportunity attacks -- one attack with their best melee weapon (its
    reach, its mastery, no maneuver or off-hand), or an unarmed strike (1 + Strength modifier) without one."""
    melee = [row for row in actions if row.economy == EconomyKind.ACTION and "#" not in row.source_definition_id
             and not any(row.parameters.get(key) for key in ("requires_held_weapon", "requires_condition", "drawn"))
             and (row.parameters.get("typed") or {}).get("weapon") is not None and not (row.parameters.get("typed") or {}).get("range_ft")]
    per_hit = lambda row: int(row.parameters.get("expected_damage") or 0) / max(1, int(row.parameters["typed"]["effects"][0].get("count") or 1))  # noqa: E731
    best = max(melee, key=lambda row: (per_hit(row), row.source_definition_id), default=None)
    if best is not None:
        typed = copy.deepcopy(best.parameters["typed"])
        typed["effects"][0]["count"] = 1
        typed.pop("opens", None)
        typed["opportunity_of"] = best.source_definition_id
        reach, expected = int(best.range_ft or 5), int(per_hit(best))
    else:
        strength = mods.get("STR", 0)
        typed = {"effects": [{"type": "attack", "attack_kind": "unarmed", "count": 1, "on_hit": [{"type": "damage", "weapon_damage": True}]}],
                 "numbers": {**numbers, "attack_bonus": pb + strength},
                 "weapon": unarmed_strike_weapon(strength),
                 "duration": {"kind": "instant"}, "range_ft": None, "source": "unarmed_strike",
                 "opportunity_of": f"action:typed.{short}.natural.unarmed_strike"}
        reach, expected = 5, 1 + strength
    return ActionDefinition(source_definition_id=f"action:typed.{short}.opportunity_attack", display_name="Opportunity Attack",
                            owner_id=actor_id, economy=EconomyKind.REACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                            range_ft=reach, parameters={"typed": typed, "expected_damage": expected})


# The printed names of the Unarmed Strike and its 2024 options, and the actions they are (typed "unarmed_option", or a
# natural weapon's attack).
_CORE_TARGETS = {"unarmed strike": ("natural", "grapple", "shove_push", "shove_prone"), "unarmed strikes": ("natural", "grapple", "shove_push", "shove_prone"), "unarmed push": ("shove_push",),
                 "grapple": ("grapple",), "grapple option": ("grapple",), "shove": ("shove_push", "shove_prone"), "shove option": ("shove_push", "shove_prone"),
                 "melee weapon attack": ("melee_weapon",), "melee weapon attacks": ("melee_weapon",)}

# Only additive hit riders can move their payment after the roll. Geometry,
# replacement attacks, augment traits and future unknown fields retain variants.
_PAID_HIT_FIELDS = {"targets", "scope", "when", "optional", "limit", "group", "precondition",
                    "extra_cp", "martial_focus", "cost", "effects", "options", "_choice", "_one_of", "_starts_on"}


def _core_modifier_pass(actions: list[ActionDefinition], owned: list[str], mechanics: dict[str, Any], primary: str, pools: Any, *,
                        automated: set[str], foundation_resource: Any, actor_id: str, numbers: dict[str, Any]) -> tuple[list[ActionDefinition], list[dict[str, Any]]]:
    """Apply reviewed modifiers to core unarmed options and each melee weapon.

    Generic printed targets select delivery categories. Paid melee hit riders
    become transactional per-hit choices; other modifiers remain variants.
    No weapon target data means no weapon changes. See ext/__init__.py.
    """
    # Explicit structured attack selectors apply to native weapon actions too,
    # which are compiled outside the aspect-action dictionary.
    # "any_attack" in a modifier's composable scope_kinds reaches weapon attacks and Unarmed Strikes too (Daemonic Augment);
    # as the scope of a weapon Aspect's talent it reaches the attacks with that Aspect's weapons.
    selectors = {mid for mid in dict.fromkeys(owned)
                 if mid not in automated and
                 (((mechanics.get(mid) or {}).get("modifier") or {}).get("scope") == "attack_or_aspect_technique"
                  or "any_attack" in ((mechanics.get(mid) or {}).get("modifier") or {}).get("scope_kinds", ())
                  or ((mechanics.get(mid) or {}).get("modifier") or {}).get("scope") == "any_attack" and mechanics[mid].get("aspect_id") in aspect_weapons())}
    wanted = [mid for mid in dict.fromkeys(owned) if mid not in automated and
              (mid in selectors or any(_norm_name(target) in _CORE_TARGETS
               for target in ((mechanics.get(mid) or {}).get("modifier") or {}).get("targets") or []))]
    if not wanted:
        return actions, []
    weapon_targets = any(_norm_name(target) in ("melee weapon attack", "melee weapon attacks")
                         for mid in wanted for target in mechanics[mid]["modifier"].get("targets") or [])
    roles: dict[str, str] = {}
    for action in actions:
        typed = (action.parameters or {}).get("typed") or {}
        role = typed.get("unarmed_option") or ("natural" if ".natural." in action.source_definition_id else None)
        if ((weapon_targets or selectors) and role is None and typed.get("weapon")
                and (selectors or not typed.get("range_ft")) and not typed.get("variant_of")
                and not typed.get("delivered_by")
                and any(e.get("type") == "attack" and e.get("attack_kind") == "weapon" for e in typed.get("effects") or [])):
            category = "ranged_weapon" if typed.get("range_ft") else "melee_weapon"
            role = f"{category}:{action.source_definition_id}"
        if role and role not in roles.values() and action.owner_id == actor_id:
            roles[action.source_definition_id] = role
    if not roles:
        return actions, []
    fake = {name: f"core:{name}" for name in _CORE_TARGETS}
    built: dict[str, dict[str, Any]] = {}
    for action in actions:
        role = roles.get(action.source_definition_id)
        if role is None:
            continue
        key = f"core-built:{role}"
        built[key] = {"action_id": action.source_definition_id, "name": action.display_name,
                      "economy": "action" if action.economy == EconomyKind.ACTION else "bonus_action", "target_kind": action.target_kind,
                      "range_ft": action.range_ft, "costs": list(action.costs), "typed": copy.deepcopy(action.parameters["typed"]),
                      "mechanic": {"name": action.display_name, "aspect_id": None, "duration": {"kind": "instant"}}, "modifiers": [], "variants": [],
                      "_action": action}
    core_mechanics = {**mechanics, **{core_key: {"name": name.title(), "aspect_id": None} for name, core_key in fake.items()}}
    # The core pass has explicit delivery-category targets, not Aspect actions.
    # Resolve those names through option_index even when the same modifier uses
    # any_attack for its Aspect abilities. An Aspect filter otherwise drops every
    # core weapon (whose aspect_id is None). Keep authority and the Aspect pass
    # untouched; only this delivery adapter narrows to its declared categories.
    for mid in wanted:
        mechanic = core_mechanics[mid]
        modifier = mechanic['modifier']
        if modifier.get("scope_kinds") or mid in selectors and modifier.get("scope") == "any_attack":
            continue  # these match the delivery rows as they are; narrowing them to named targets would drop them
        core_mechanics[mid] = {**mechanic, 'modifier': {
            **modifier, 'scope': 'named',
            'targets': [target for target in modifier['targets'] if _norm_name(target) in _CORE_TARGETS]}}
    rows = []
    # "When you hit with an Unarmed Strike" changes the strike itself; "when a creature fails the saving throw against your
    # Unarmed Strike's Grapple or Shove option" changes those options -- never the other way round (owner 2026-09-28).
    for saves, group in ((False, [mid for mid in wanted if (mechanics[mid]["modifier"].get("when") or "use") != "failed_save"]),
                         (True, [mid for mid in wanted if mechanics[mid]["modifier"].get("when") == "failed_save"])):
        if not group:
            continue
        option_index = {core_key: [f"core-built:{role}" for category in _CORE_TARGETS[name] for role in roles.values()
                                   if role.split(":", 1)[0] == category
                                   and ((role != "natural" and not role.startswith("melee_weapon:")) == saves
                                        or name in ("grapple", "grapple option", "shove", "shove option"))]
                        for name, core_key in fake.items()}
        earlier = {key: list(row["variants"]) for key, row in built.items()}  # apply_modifiers starts each ability's list afresh
        rows += apply_modifiers(built, [*group, *fake.values()], core_mechanics, primary, pools, automated=automated,
                                foundation_resource=foundation_resource, option_index=option_index)
        for key, row in built.items():
            row["variants"] = [*earlier.get(key, []), *row["variants"]]
    out = []
    for action in actions:
        role = roles.get(action.source_definition_id)
        if role is None:
            out.append(action)
            continue
        row = built[f"core-built:{role}"]
        hit_choices: dict[str, dict[str, Any]] = {}
        remaining = []
        for variant in row["variants"]:
            composition = variant.get("_compose") or {}
            modifier = composition.get("modifier") or {}
            if (role.startswith("melee_weapon:") and composition.get("when") == "hit"
                    and _pays(modifier) and not modifier.get("precondition")
                    and modifier.get("limit") in (None, "none") and not modifier.get("group")
                    and composition.get("added") and not composition.get("traits")
                    and all(field in _PAID_HIT_FIELDS or not value for field, value in modifier.items())):
                key = composition["key"]
                choice = hit_choices.setdefault(key, {"id": key, "name": mechanics[key]["name"], "options": []})
                costs: dict[str, int] = {}
                for resource, amount in variant["costs"]:
                    costs[resource] = costs.get(resource, 0) + amount
                for resource, amount in action.costs:
                    costs[resource] = costs.get(resource, 0) - amount
                choice["options"].append({"id": variant["action_id"], "label": variant["name"].split(" + ", 1)[-1],
                    "costs": [[resource, amount] for resource, amount in costs.items() if amount > 0],
                    "effects": copy.deepcopy(composition["added"])})
            else:
                remaining.append(variant)
        if hit_choices:
            row["typed"]["paid_hit_choices"] = list(hit_choices.values())
            for group in row["typed"].get("attack_modifier_loadout") or []:
                if group["id"] in hit_choices:
                    group["legacy_paid"] = True
        # Weapon damage lives in typed.weapon, not the effect list. Preserve its
        # established AI score when the pass only adds post-hit choice metadata
        # (and when an unrelated core option has no matching modifier).
        expected = (action.parameters.get("expected_damage", 0)
                    if row["typed"]["effects"] == action.parameters["typed"]["effects"]
                    else _expected_damage(row["typed"]["effects"], numbers, weapon=row["typed"].get("weapon"), source=action.source_definition_id))
        out.append(action.model_copy(update={"parameters": {**action.parameters, "typed": row["typed"],
                                                             "expected_damage": expected}}))
        for variant in remaining:
            extra = {key: value for key, value in action.parameters.items() if key not in ("typed", "expected_damage")}
            made = _action_definition(variant, actor_id, numbers)
            if not ((variant.get("_compose") or {}).get("modifier") or {}).get("economy"):
                made = made.model_copy(update={"economy": action.economy})
            out.append(made.model_copy(update={"parameters": {**extra, **made.parameters}}))
    return out, [row for row in rows if row.get("id") in wanted]


def _unarmed_options(opportunity: ActionDefinition, short: str, actor_id: str, pb: int, mods: dict[str, int], attacks: int, *,
                    shield: bool, pick_up: str | None) -> list[ActionDefinition]:
    """Owner 2026-09-26 (2024 Unarmed Strike options): Grapple and Shove replace one attack of the Attack action; the
    target (no more than one size larger) makes a Strength or Dexterity save against 8 + Strength + PB. Grapple needs a
    free hand, queried at runtime through the shared occupancy plug-in. Also taking up someone else's
    dropped weapon within 5 ft."""
    follow = copy.deepcopy(opportunity.parameters["typed"])
    rest = [{**follow["effects"][0], "count": attacks - 1}] if attacks > 1 else []
    per_hit = int(opportunity.parameters.get("expected_damage") or 0)
    # The save is the Shove/Grapple's own: DC 8 + Strength + PB, never the template's weapon save DC. The attacks
    # that follow it are the *remaining attacks of the same Attack action*, and those keep the template's own
    # delivery -- its attack_bonus, attack_kind, weapon damage, damage ability, enchantments and mastery. They may
    # therefore be weapon attacks (2024 Attack action: make a weapon attack, an Unarmed Strike, Grapple or Shove,
    # one per attack), so overwriting attack_bonus with the unarmed bonus would pair a weapon's damage with an
    # unrelated to-hit. The template already falls back to the unarmed strike (pb + Strength, 1 + Strength) when
    # no melee weapon is in hand (:3330), so an unarmed character's remaining attacks are unarmed already.
    base = {**follow, "attack_action": True, "numbers": {**follow["numbers"], "save_dc": 8 + pb + mods.get("STR", 0)}}
    # Extra Attack follow-ups still use the delivering weapon. Retain its
    # general identity so execution-time equipment queries can check them
    # after the Grapple/Shove resolves, without gating the unarmed option.
    if source_weapon := base.pop("opportunity_of", None):
        base["weapon_source_id"] = source_weapon

    def option(key: str, name: str, on_fail: list[dict[str, Any]]) -> ActionDefinition:
        attempt = {"type": "save", "ability": "STR_OR_DEX", "max_size_larger": 1, "on_fail": on_fail}
        return ActionDefinition(source_definition_id=f"action:typed.{short}.unarmed.{key}", display_name=name, owner_id=actor_id,
                                economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                                parameters={"typed": {**base, "effects": [attempt, *copy.deepcopy(rest)], "unarmed_option": key},
                                            "expected_damage": per_hit * (attacks - 1)})

    out = [option("shove_push", "Shove: Push 5 ft", [{"type": "forced_movement", "distance_ft": 5, "direction": "away", "applies_to": "target"}]),
           option("shove_prone", "Shove: Prone", [{"type": "condition", "condition": "prone", "applies_to": "target"}])]
    out.append(option("grapple", "Grapple", [{"type": "condition", "condition": "grappled", "applies_to": "target", "until_escape": True}]))
    if pick_up is None:
        return out
    out.append(ActionDefinition(
        source_definition_id=f"action:typed.{short}.take_weapon", display_name="Take a dropped weapon", owner_id=actor_id,
        economy=EconomyKind[pick_up], resolution_kind="TYPED", target_kind="SELF",
        parameters={"typed": {"effects": [{"type": "take_weapon"}], "numbers": {}, "duration": {"kind": "instant"}},
                    # Catalog policy marker for the shared equipment plug-in,
                    # including initially unarmed actors who later take gear.
                    # Historical bundles remain immutable and unmarked.
                    "equipment_hands_model": 1,
                    "expected_damage": 0, "requires_dropped_nearby": True}))
    return out


def _one_handed_melee(weapon: dict[str, Any]) -> bool:
    properties = weapon["properties"]
    return not _has_property(properties, "Two-Handed") and not re.search(r"\bRange \d", properties) and "ammunition" not in properties.lower()


def _qualifying_pair(weapons: list[dict[str, Any]], pairable: list[int], mixed: bool = False, extra_melee: int = 0) -> bool:
    """Two one-handed melee weapons that pair (``mixed``: or one and a ranged one), or one Paired weapon (its own twin)."""
    melee = [index for index in pairable if index < len(weapons) and _one_handed_melee(weapons[index])]
    any_1h = [index for index, weapon in enumerate(weapons) if _one_handed_melee(weapon)]
    return len(melee) >= 2 or bool(extra_melee and any_1h) or bool(mixed and (melee or extra_melee) and len(pairable) + extra_melee >= 2) or any(_has_property(weapons[index]["properties"], "Paired") for index in melee)


def _mastery_allowed(rules: dict[str, Any], item_id: str, proficient: bool, aspects: set[str]) -> bool:
    """Owner 2026-09-26: a weapon's mastery needs a feature granting it -- the Way of Weapons for every weapon, a
    specialist Aspect (Sword, Spear, Sabers, Axes, Chains, Sniper, Monkey Style) for its own family."""
    requirement = rules.get("mastery_requires")
    if requirement != "aspect":
        return _meets(requirement, proficient)
    if not proficient:
        return False  # a mastery is used with a weapon one is trained with
    name = item_id.split(".")[-1]
    groups = (rules.get("proficiency") or {}).get("groups") or {}
    for aspect, group in (rules.get("mastery_aspects") or {}).items():
        members = "*" if group == "any" else groups.get(group, [])
        if aspect in aspects and (members == "*" or name in members):
            return True
    return False


_METHOD_SYNONYMS = {"hook": "hooking", "pin": "pinning", "disarm": "disarming"}


def _weapon_words(rules: dict[str, Any], item_id: str, properties: str) -> set[str]:
    """What a Weapon Method's requirement can name: the Treasury and Armory tags and properties, plus the weapon's kind."""
    from factory_authoring.starting_kits import _authorities

    info = _authorities()[1].get(item_id) or {}
    words = {tag.strip().lower() for tag in str(info.get("tags") or "").split(",") if tag.strip()}
    for prop in properties.split(","):
        prop = re.sub(r"\s+Method$", "", prop.strip())
        prop = re.sub(r"\s*\(.*?\)|\s+\d+(?:[d/]\d+)?$", "", prop).strip()
        if prop:
            words.add(prop.lower())
    words |= {_METHOD_SYNONYMS[word] for word in list(words) if word in _METHOD_SYNONYMS}
    family = str(info.get("weapon_family") or "")
    name = item_id.split(".")[-1]
    groups = (rules.get("proficiency") or {}).get("groups") or {}
    words |= {kind for kind, test in (("long", family.startswith("Long")), ("projectile", family.startswith("Projectile")),
                                      ("staff", name in groups.get("staff", [])), ("staff-like", name in groups.get("staff", [])),
                                      ("spear", name in groups.get("spear", [])), ("fork", name in ("cha_hu_cha", "duan_cha")),
                                      ("polearm", name in groups.get("polearm", []))) if test}
    return words


def _weapon_methods(rules: dict[str, Any], item_id: str, properties: str, granted: set[str] = frozenset()) -> list[tuple[str, dict[str, Any]]]:
    words = _weapon_words(rules, item_id, properties)
    return [(name, method) for name, method in (rules.get("weapon_methods") or {}).items()
            if isinstance(method, dict) and (name in granted or words & {str(word).lower() for word in method.get("requires") or []})]


def _method_rider(name: str, method: dict[str, Any], *, damage_type: str, key: str, free: bool = False, landed: bool = False) -> dict[str, Any]:
    """One Weapon Method on the Attack action's first hit (typed_executor.block_weapon_method, once per turn), or ``free``:
    beside that one and at no cost; ``landed``: its save has already failed."""
    def fill(rows: list[Any]) -> list[Any]:
        text = json.dumps(rows).replace("<weapon_damage_type>", damage_type).replace("<weapon>", key)
        return json.loads(text)

    effects = fill(method.get("effects") or [])
    if landed:
        effects = fill(method.get("on_fail") or [])
    elif method.get("save"):
        effects = [{"type": "save", "ability": str(method["save"]).upper(), "on_fail": [*fill(method.get("on_fail") or []), {"type": "method_landed", "method": name, "with": key}],
                    **({"advantage_if_larger": int(method["advantage_if_larger"])} if method.get("advantage_if_larger") is not None else {})}]
    if method.get("kind") == "major" and not free:
        effects = [{"type": "spend_resource", "resource_id": RESOURCE_IDS["martial_focus"], "flat": 1, "applies_to": "self"}, *effects]
    return {"type": "weapon_method", "method": name, "with": key, "first_hit_only": not free, "free": free, "effects": effects}


def _improvised_proficient(owner_sheet: dict[str, Any], ids: list[str]) -> bool:
    """Proficiency with improvised weapons: a grant naming the "improvised" group (Jester, Drunken Style, Monkey Style,
    Dual Wielding's Mixed Defense), in combat/rules/weapon_specials.json."""
    rules = _weapon_rules().get("proficiency") or {}
    owned = set(ids) | set((owner_sheet.get("aspects_and_talents") or {}).get("aspect_record_ids") or [])
    return any(key in owned and "improvised" in _grant_groups(grant) for key, grant in (rules.get("grants") or {}).items())


def _trained(rows: list[dict[str, Any]], name: str, dice: DiceSpec, *, skilled: bool = False) -> tuple[DiceSpec, int, int]:
    """(damage dice, bonus to hit, bonus damage) of a weapon under its owner's "weapon_training" rows: "groups" (the weapon groups of
    combat/rules/weapon_specials.json, or "improvised"), "die_by_cl" [[from CL, to CL, count, sides], ...] as a minimum,
    "hit", "damage", "one_handed" (a two-handed melee weapon needs one hand), and "if_skilled": only a weapon the owner's
    Path already knows. ("paid_ft": a strike paid with Qi reaches that much farther.)"""
    groups, hit, damage = (_weapon_rules().get("proficiency") or {}).get("groups") or {}, 0, 0
    for row in rows:
        if not any(name in groups[group] for group in row["groups"]) or row.get("if_skilled") and not skilled:
            continue
        hit += int(row.get("hit") or 0)
        damage += int(row.get("damage") or 0)
        for low, high, count, sides in row.get("die_by_cl") or []:
            if low <= row["cl"] <= high and count * (sides + 1) > dice.count * (dice.sides + 1):
                dice = dice.model_copy(update={"count": count, "sides": sides})
    return dice, hit, damage


def _grant_groups(grant: dict[str, Any]) -> list[str]:
    group = grant.get("group")
    return [str(name) for name in group] if isinstance(group, list) else [str(group)]


def _improvised_weapon(short: str, actor_id: str, numbers: dict[str, int], pb: int, mods: dict[str, int], attacks: int, *,
                       proficient: bool, trainings: list[dict[str, Any]]) -> list[ActionDefinition]:
    """2024 Improvised
    Weapons: 1d4 of a fitting type (Bludgeoning here), no proficiency bonus unless a feature grants it, thrown 20/60;
    a "weapon_training" row for improvised weapons raises the die, adds to hit, and may give Finesse, another ability, a longer throw
    and other damage while one of its owner's states lasts ("in_state").
    Grabbing one is the turn's free object interaction; a thrown one is gone. The maps have no loose objects yet, so
    something is always at hand."""
    dice, trained_hit, magic = _trained(trainings, "improvised", DiceSpec(count=1, sides=4, modifier=0))
    own = [row for row in trainings if "improvised" in row["groups"]]
    strength = max(mods.get(ability, 0) for ability in ("STR", *(("DEX",) if any(row.get("finesse") for row in own) else ()),
                                                     *(row["ability"] for row in own if row.get("ability"))))
    near_ft = max([20, *(int(row.get("thrown_ft") or 0) for row in own)])
    to_hit = strength + (pb if proficient else 0) + trained_hit
    weapon = {"ability_modifier": strength, "damage": {"count": dice.count, "sides": dice.sides, "modifier": strength + magic}, "damage_type": "BLUDGEONING", "damage_types": ["BLUDGEONING"],
              "properties": "Improvised"}
    per_hit = dice.count * (dice.sides + 1) // 2 + strength + magic
    for held in (row["in_state"] for row in own if row.get("in_state")):
        weapon.setdefault("in_state", []).append({"name": held["name"], "damage": {**dict(zip(("count", "sides"), held["dice"])), "modifier": strength + magic},
                              "damage_type": held["damage_types"][0].upper(), "damage_types": [kind.upper() for kind in held["damage_types"]]})
    hit = [{"type": "damage", "weapon_damage": True}]
    def typed(effects: list[dict[str, Any]], *, attack_delivery: str = "melee", **extra: Any) -> dict[str, Any]:
        return {"effects": effects, "numbers": {**numbers, "attack_bonus": to_hit},
                "weapon": {**weapon, "attack_delivery": attack_delivery}, "duration": {"kind": "instant"},
                "source": "improvised_weapon", "proficient": proficient, "mundane": not magic, **extra}
    held = {"requires_condition": "condition:typed.improvised", "requirement_text": "Grab an improvised weapon first."}
    from .object_interaction import FLAG
    return [
        ActionDefinition(source_definition_id=f"action:typed.{short}.improvised.grab", display_name="Grab an improvised weapon",
                         owner_id=actor_id, economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                         parameters={"typed": typed([{"type": "grab_improvised"}]), "expected_damage": 0,
                                     "requires_absent_condition": "condition:typed.improvised", "blocked_by_turn_flag": FLAG, "free_primary": True}),
        ActionDefinition(source_definition_id=f"action:typed.{short}.improvised.attack", display_name="Improvised weapon attack",
                         owner_id=actor_id, economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5,
                         parameters={"typed": typed([{"type": "attack", "attack_kind": "weapon", "count": attacks, "on_hit": hit}], range_ft=None),
                                     "expected_damage": attacks * per_hit, **held}),
        ActionDefinition(source_definition_id=f"action:typed.{short}.improvised.thrown", display_name="Improvised weapon thrown",
                         owner_id=actor_id, economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=60,
                         parameters={"typed": typed([{"type": "remove_condition", "condition": "improvised", "applies_to": "self"},  # it leaves the hand
                                                     {"type": "attack", "attack_kind": "weapon", "count": 1, "on_hit": hit}],
                                                    range_ft=near_ft, long_range_ft=60, attack_delivery="ranged"),
                                     "expected_damage": per_hit, **held}),
    ]


def _alternative_payments(reactions: list[dict[str, Any]], mechanics: dict[str, Any]) -> list[dict[str, Any]]:
    """``substitute`` offers a free response for ``less`` (e.g. 1) of its price and the listed payment effects."""
    offers = []
    for row in reactions:
        if payment := (mechanics.get(row.get("feature_id")) or {}).get("substitute"):
            cost, = row["costs"]
            offer = {**row, "free": True, "optional": True, "name": payment["name"], "pay_effects": payment["effects"],
                     "costs": [{**cost, "amount": cost["amount"] - payment["less"]}]}
            if row["block"] == "on_event":
                wrapper, = row["effects"]
                offer.update(payment["where"], effects=wrapper["effects"])
            else:
                offer["where"] = {**(row.get("where") or {}), **payment["where"]}
            offers.append(offer)
    return offers


_NESTED_EFFECTS = ("on_fail", "on_success", "on_hit", "on_miss", "effects", "then", "else")
# Blocks that only deliver, pay for or gate other effects: on their own they change nothing.
# A "zone" line alone is only the area's marker: an ability does something with it when it carries a compiled zone
# (_zone_abilities marks those), not otherwise.
_NOT_AN_EFFECT = {"save", "spend_resource", "if_marked", "ignore_resistance", "zone"}


def _does_something(effects: Any, *, source: str = "<unattributed>") -> bool:
    """Whether combat/typed_executor.py runs anything for these effects: a known block other than a bare
    delivery or cost, directly or inside a save/attack branch, or a later trigger it registers. Anything
    else (riders, zone/damage_modifier text) is logged only."""
    from .effect_kinds import EFFECTS
    from .typed_executor import BLOCKS

    # An engine effect kind (combat/effect_kinds.py) runs too (playtest 2026-09-29: Rolling Blackout, Steal Weapon, the
    # choice toggles were marked inert -- off the AI's menu, and "not automated" in the log when a player used them).
    plugged = EFFECTS
    for effect in effects or []:
        if not isinstance(effect, dict):
            continue
        kind = effect.get("type")
        if kind in plugged or kind == "zone" and effect.get("zone_spec"):
            return True
        if effect.get("deferred"):
            if (kind == "extra_damage" and require_on_hit(effect, source) is not None) or kind in ("gain_resource", "mark", "spend_mark"):
                return True
            continue
        if kind in BLOCKS and kind not in _NOT_AN_EFFECT:
            return True
        if any(_does_something(effect.get(key), source=source) for key in _NESTED_EFFECTS if isinstance(effect.get(key), list)):
            return True
    return False


def _classify_unarmed_attacks(actions: list[ActionDefinition], *, mundane: bool = True) -> list[ActionDefinition]:
    """Say in the packet whether an unarmed attack deals nonmagical damage.

    Every printed "nonmagical" defence reads the attack's own packet: ``mundane`` is the flag the
    defence reader (``combat/typed_reactions._counts_as_mundane``) and the plug-ins that answer the
    ``damage_defenses`` seam ask about. A weapon attack carries it when the weapon has no refinement
    and no enchantment (see the weapon row above), but an unarmed attack -- a natural weapon, the
    opportunity attack of a fighter with no weapon in hand, a weapon-delivered Strike with no fitting
    weapon -- carried no flag at all, so a defence printed against nonmagical damage silently did
    not apply to it.

    An unarmed strike deals nonmagical damage, so the compiled packet says so, once, for every action
    the character owns (including the ones a plug-in built). A technique that makes its own attacks
    magical stamps its packet ``mundane`` false itself, which this stamp never overwrites.
    Nothing here names an ability.
    """
    for action in actions:
        typed = (action.parameters or {}).get("typed")
        if not isinstance(typed, dict) or "mundane" in typed:
            continue
        unarmed = any(isinstance(effect, dict) and effect.get("type") == "attack"
                      and str(effect.get("attack_kind") or "").lower() == "unarmed"
                      for effect in typed.get("effects") or [])
        if unarmed:
            action.parameters["typed"] = {**typed, "mundane": mundane}
    return actions


def _with_rider_utility(action: ActionDefinition) -> ActionDefinition:
    """Publish a typed scoring hint without changing any executable action data."""
    from .rider_value import estimate_rider_utility, lasting_worth

    typed = action.parameters.get("typed")
    if action.resolution_kind != "TYPED" or not isinstance(typed, dict):
        return action
    disabled = any(action.parameters.get(key) or typed.get(key)
                   for key in ("inert", "player_only", "setting_only", "gm_only", "manual"))
    utility = estimate_rider_utility(typed, target_kind=action.target_kind,
                                     economy=action.economy.value, setting_only=disabled,
                                     source_id=typed.get("source") or action.source_definition_id)
    replacement = typed.get("replacement")
    if not disabled and isinstance(replacement, dict) and replacement.get("reliable"):
        # Preserve the existing reliable-replacement floor; its effect may also
        # be recognized by the general estimator, so never add the two hints.
        utility = max(utility, RELIABLE_RIDER_VALUE)
    if not disabled and action.economy in (EconomyKind.ACTION, EconomyKind.BONUS_ACTION, EconomyKind.NONE):
        utility = max(utility, lasting_worth(typed, action.costs, action.parameters.get("expected_damage"),
                                             economy=action.economy.value.lower(), target_kind=action.target_kind))
    parameters = dict(action.parameters)
    if parameters.get("expected_damage") and (gated := _gated_damage(typed.get("effects"), typed.get("numbers") or {})):
        parameters["gated_damage"] = gated
    parameters.pop("rider_utility", None)  # do not carry a stale pre-transform hint
    if utility:
        parameters["rider_utility"] = utility
    return action.model_copy(update={"parameters": parameters}) if parameters != action.parameters else action


def _other_targets(row, numbers):
    """The first creature cannot be picked again for a chain or a jump to its neighbours."""
    if row.get("type") != "extra_targets":
        return False
    from .typed_amounts import by_cl
    near = by_cl(row.get("within_ft_of_first_by_cl"), numbers, row.get("within_ft_of_first"))
    return row.get("chain") or row.get("exclude_first", near)


def _gated_damage(effects: Any, numbers: dict[str, int]) -> list[list[Any]]:
    """[gate, average damage] for each part of the damage that only some targets take (rider_value.damage_against reads it)."""
    from .rider_value import DAMAGE_GATES

    parts = []
    for row in effects or ():
        if _other_targets(row, numbers):
            continue
        if row.get("type") in DAMAGE_GATES and row.get("applies_to") in (None, "target"):
            if amount := _expected_damage(row.get("effects") or [], numbers):
                parts.append([{key: value for key, value in row.items() if key not in ("effects", "else")}, amount])
        else:
            for key in ("on_fail", "on_hit", "effects"):
                parts += _gated_damage(row.get(key), numbers)
    return parts


def _expected_damage(effects: list[dict[str, Any]], numbers: dict[str, int], *, weapon: dict[str, Any] | None = None,
                     source: str = "<unattributed>", others=None) -> int:
    """Average damage of the typed effects, for the combat AI's scoring.

    This is a damage estimate and nothing else: a rider that deals no damage (a mark, a check penalty)
    contributes zero here, so the AI's enemy-HP finishing test (``gate4_controller``) never mistakes it
    for damage that could finish a wounded creature. What a replacement variant is worth choosing for
    is rider utility, not damage, and travels beside this number as ``rider_utility`` on the same
    compiled row (see ``RELIABLE_RIDER_VALUE`` and ``_replacement_summary``).
    """
    total = 0
    secondary = [] if others is None else others
    for effect in effects:
        if not isinstance(effect, dict):
            continue
        if effect.get("event") == "own_hit" or effect.get("event") == "damaged" and effect.get("by") == "self" or effect.get("type") == "damage" and effect.get("applies_to") == "self":
            continue  # what it costs its user in life is no harm to anybody else
        if effect.get("deferred") and not (effect.get("type") == "extra_damage" and require_on_hit(effect, source) is not None):
            continue  # a later trigger deals nothing on use; a "when you hit" bonus counts as one use (owner 2026-09-26)
        if weapon and effect.get("attack_kind") == "unarmed" and any(hit.get("weapon_damage") for hit in effect.get("on_hit", ())):
            die = weapon["damage"]
            total += int(effect.get("count", 1) * weapon.get("fixed_damage", die["count"] * (die["sides"] + 1) / 2 + die["modifier"]))
        if _other_targets(effect, numbers):
            secondary.append(_expected_damage(effect.get("effects") or [], numbers, weapon=weapon, source=source))
            continue
        dice = dice_for_cl(effect.get("dice_by_cl"), numbers.get("cl")) or effect.get("dice")
        if effect.get("type") in {"damage", "extra_damage"} and isinstance(dice, dict):
            count = dice.get("count") if dice.get("count") is not None else numbers.get("pb", 0)
            total += (int(count or 0) * (int(dice.get("sides") or 0) + 1)) // 2 + int(dice.get("bonus") or 0)
        if effect.get("type") in {"damage", "extra_damage"}:
            # Flat parts count too (e.g. Cutting Current's "+ your Proficiency Bonus"). "attack_ability_modifier"
            # resolves against the delivered weapon, exactly as combat/typed_executor.py's formula table does.
            attack_mod = (int(numbers.get("key_mod") or 0) if (weapon or {}).get("ability_modifier") is None
                          else int(weapon["ability_modifier"]))
            total += int(effect.get("flat") or 0) + {"pb": int(numbers.get("pb") or 0), "half_pb": int(numbers.get("pb") or 0) // 2,
                                                     "key_ability_modifier": int(numbers.get("key_mod") or 0),
                                                     "attack_ability_modifier": attack_mod,
                                                     "cl": int(numbers.get("cl") or 0)}.get(str(effect.get("formula") or ""), 0)
        for key in ("on_fail", "on_hit", "effects"):  # "effects" is if_marked's nested branch (owner 2026-09-26)
            total += _expected_damage(effect.get(key) or [], numbers, weapon=weapon, source=source, others=secondary)
    # Some actions find all their victims themselves. Only then is that their damage estimate.
    return sum(secondary) if others is None and not total else total


# ------------------------------------------------------------------ modifiers (owner 2026-09-25)
MAX_VARIANTS_PER_ABILITY = 12
MAX_VARIANTS = 120


def _norm_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower().replace("’", "'")).strip()


# Bookkeeping the compiler stamps on an effect when it attaches a modifier: two effects that
# differ only here are the same printed effect, and must compare equal.
_EFFECT_BOOKKEEPING = ("source_modifier", "modifier_once")

# The lists an effect uses to hold further effects. They are left out of a comparison key so that
# replacing a save is not read as replacing the whole attack that carried it.
_EFFECT_BRANCHES = ("on_hit", "on_miss", "on_fail", "on_success", "effects")

# What the combat AI is willing to pay for a rider that now lands on every hit instead of only
# when the target fails a save (used by _replacement_summary). The controller already scores an
# optional rider at +8, so a guaranteed one uses the same scale. This is rider UTILITY, not damage:
# it is published on its own ``rider_utility`` key so the AI's enemy-HP finishing test keeps using
# ``expected_damage`` alone, and a mark that deals no damage can never look like a finishing blow
# (review LUNA74r2 finding 2).
RELIABLE_RIDER_VALUE = 8


def _effect_key(effect: dict[str, Any]) -> str:
    """A comparison key for one typed effect: itself, without its nested effects or compiler bookkeeping.

    Two effects share a key when they are the same printed effect, however differently their own
    outcomes are filled in. A replacement that empties a save changes the save's contents, not the
    attack that carried it, so only the save may read as removed.
    """
    return json.dumps({key: value for key, value in sorted(effect.items())
                       if key not in _EFFECT_BOOKKEEPING and key not in _EFFECT_BRANCHES},
                      sort_keys=True, default=str)


def _index_effects(effects: list[Any], save_gated: bool = False,
                   out: dict[str, dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Group a typed effect tree by effect, recording where each one sat.

    A ``save`` effect's own outcomes (``on_fail``/``on_success``) are gated; what an attack or an
    ability does on a hit is not. Placement is exactly what a replacement changes: it can move an
    effect out of a failed save and onto the hit itself, without changing the effect at all.
    """
    out = {} if out is None else out
    for effect in effects or []:
        if not isinstance(effect, dict):
            continue
        entry = out.setdefault(_effect_key(effect), {"effect": effect, "save_gated": False, "open": False})
        entry["save_gated"] = entry["save_gated"] or save_gated
        entry["open"] = entry["open"] or not save_gated
        for branch in _EFFECT_BRANCHES:
            _index_effects(effect.get(branch), save_gated or effect.get("type") == "save", out)
    return out


def _replacement_summary(base_effects: list[Any], variant_effects: list[Any], when: str | None) -> dict[str, Any] | None:
    """What an optional ``replace_*`` modifier removed from, and made unconditional in, its target ability.

    A replacement variant is printed as the base ability with part of it swapped out, so the variant
    keeps the base's own rules text -- which still promises the part that is now gone. Comparing the
    two effect trees once, here, gives presentation a record of the trade in ``typed["replacement"]``:
    ``removed`` (what the base did and the variant no longer does), ``reliable`` (a save-gated effect
    that now lands on every hit), and ``added`` (what the variant does that the base never did).
    ``save_gated`` marks which removed effects a FAILED SAVE used to grant, because only those may be
    explained to a player as "what a failed save would have given": a ``replace_healing`` variant
    removes ordinary immediate healing, which no failed save ever provided (review LUNA74r2 finding 3).
    Ordinary modifiers return None, so no other ability's compiled data or estimate changes.
    """
    if not str(when or "").startswith("replace_"):
        return None
    before, after = _index_effects(base_effects), _index_effects(variant_effects)
    removed = [(key, entry) for key, entry in before.items() if key not in after]
    reliable = [entry["effect"] for key, entry in after.items() if entry["open"] and before.get(key, {}).get("save_gated")]
    if not removed and not reliable:
        return None
    return {"when": str(when), "removed": [entry["effect"] for _key, entry in removed],
            "save_gated": [entry["effect"] for _key, entry in removed if entry["save_gated"]],
            "added": [entry["effect"] for key, entry in after.items() if key not in before],
            "reliable": reliable}


# What a folded modifier row does not carry onto the zone: its type, and the compiler's bookkeeping about the
# modifier it came from (evidence is the printed-text pointer).
_ZONE_FOLD_SKIP = ("type", "evidence", "modifier_once_period", *_EFFECT_BOOKKEEPING)


def _fold_zone_record_fields(effects: list[dict[str, Any]], added: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A modifier's zone-record fields change the area the ability already makes, not a second one.

    A modifier that says how the area is recorded (who it rides, where it is centred, who sees
    through it, how big it is: _ZONE_RECORD_KEYS) carries them on a zone effect. When the ability
    already states a zone, they are folded into it and that row is dropped -- one zone per
    activation, the same zone the printed ability makes. With no stated zone the row is kept and
    becomes the area's only zone effect.

    Return the effects and what is still to add. Copy the tree only for a fold. Other keys (triggers,
    inside, terrain, difficult...) go onto that zone where it does not already state them; how thickly it
    obscures is replaced (Dense Veil thickens the light Smoke Veil).
    """
    folded = [row for row in added if row.get("type") == "zone" and any(key in row for key in _ZONE_RECORD_KEYS)]
    if not folded:
        return effects, added
    tree = copy.deepcopy(effects)
    existing = next((row for row in _walk(tree) if row.get("type") == "zone"), None)
    if existing is None:
        return effects, added
    for row in folded:
        for key, value in row.items():
            if key in _ZONE_FOLD_SKIP:
                continue
            if key == "visual" and isinstance(existing.get("visual"), dict):
                existing["visual"] = {**existing["visual"], **copy.deepcopy(value)}
            elif key in _ZONE_RECORD_KEYS or key == "obscured":
                existing[key] = copy.deepcopy(value)
            else:
                existing.setdefault(key, copy.deepcopy(value))
    return tree, [row for row in added if row not in folded]


def _insert_after_mark(rows: list[Any], added: list[dict[str, Any]], wanted: set[str]) -> tuple[list[Any], bool]:
    """``rows`` with ``added`` copied in immediately after each row applying a wanted mark, and whether any landed.

    Follows the ordinary effect branches only: a mark inside a zone trigger is a separate later
    activation, not part of this use (combat/effect_rows.walk_effects), so it is not a landing here.
    """
    placed = False
    out: list[Any] = []
    for row in rows or []:
        if not isinstance(row, dict):
            out.append(row)
            continue
        out.append(row)
        if row.get("type") == "mark" and _norm_name(row.get("mark")) in wanted:
            out.extend(copy.deepcopy(added))
            placed = True
        for branch in _EFFECT_BRANCHES:
            sub = row.get(branch)
            if isinstance(sub, list):
                new_sub, hit = _insert_after_mark(sub, added, wanted)
                if hit:
                    row[branch] = new_sub
                    placed = True
    return out, placed


def _attach(effects: list[dict[str, Any]], added: list[dict[str, Any]], when: str, *, zone_saves: bool = False,
            at_mark: list[str] | None = None) -> list[dict[str, Any]]:
    """Where a modifier's effects land in the ability it changes. ``zone_saves``: a named modifier may ride a save that
    only the ability's zone triggers make (see below); broad modifiers (any technique) never do. ``at_mark``: the
    printed mark names a mark-targeted modifier changes ("when you apply Shadow Mark"); its effects land right
    after that mark, in the branch that applies it, so they run exactly when the mark does. A row that carries
    {"type": "same_effects"} (more creatures get what the ability does) takes the ability's own effects there."""
    tree = copy.deepcopy(effects)
    added = [{**row, "effects": copy.deepcopy(effects)} if row.get("effects") == [{"type": "same_effects"}] else row for row in added]
    for row in [row for row in added if row.get("lands")]:  # an extra with a second part elsewhere ("+2d6 damage; take 2 x PB")
        tree = _attach(tree, [{key: value for key, value in row.items() if key != "lands"}], row["lands"], zone_saves=zone_saves)
    added = [row for row in added if not row.get("lands")]
    if when == "replace_healing":
        at = next((index for index, row in enumerate(tree) if row.get("type") == "healing"), len(tree))
        return [*tree[:at], *added, *(row for row in tree[at:] if row.get("type") != "healing")]  # in its place: what follows reads what it healed
    attack = next((row for row in _walk(tree) if row.get("type") == "attack"), None)
    save = next((row for row in _walk(tree) if row.get("type") == "save" and isinstance(row.get("on_fail"), list)), None)
    # An area whose save comes when a creature enters it or starts its turn there keeps that save in its zone triggers
    # (Shape Current's Pressure Basin). Only when the ability has no save elsewhere, a modifier about that save (failed_save,
    # save_result, replace_save) rides that one ("fails its saving throw against your Pressure Basin": Crushing Current;
    # rider lane C13). Hit, success and use modifiers keep their old landing.
    zone_rows = [trigger.get("effects") for row in _walk(tree) if row.get("type") == "zone"
                 for trigger in row.get("triggers") or [] if isinstance(trigger, dict) and isinstance(trigger.get("effects"), list)]
    if save is None and zone_saves and when in ("failed_save", "save_result", "replace_save"):
        save = next((row for rows in zone_rows for row in _walk(rows) if row.get("type") == "save" and isinstance(row.get("on_fail"), list)), None)
    if when == "before":  # before the ability's own effects ("one target has Disadvantage on the save")
        return added + tree
    if when == "before_damage":  # once it hits or the save fails, before any damage is dealt
        if attack is not None:
            attack.setdefault("before_damage", []).extend(added)
        elif save is not None:
            save["on_fail"][:0] = added
        return tree
    # A contest standing in for its ability's attack or check (a row marked "success_branch": true, e.g. the Brutal Shove contest):
    # a "hit" or "success" modifier rides on its on_success.
    contest = next((row for row in _walk(tree) if row.get("success_branch")), None)
    if when == "hit" and attack is save is contest is None:  # a coated weapon: what its later hit adds
        coat = next((row for row in _walk(tree) if row.get("deferred") and row.get("on_hit_bonus")), None)
        if coat is not None:
            coat.setdefault("effects", []).extend(added)
            return tree
    if when == "replace_save" and save is not None:
        # Bitter Trace replaces Deliver the Dose's saving-throw effect, retaining its attack damage.
        for row in _walk(tree):
            if row.get("type") != "zone":
                continue
            for trigger in row.get("triggers") or []:
                rows = trigger.get("effects") or []
                if save in rows:
                    # The replacing save brings its own printed timing; the replaced save's area-wide
                    # cap (first_each_round / per_round) belonged to its text, so it does not carry over.
                    trigger.pop("first_each_round", None)
                    trigger.pop("per_round", None)
                    index = rows.index(save)
                    rows[index:index + 1] = added
                    return tree
        for rows in [tree, *[row.get(branch) or [] for row in _walk(tree)
                            for branch in _EFFECT_BRANCHES], *zone_rows]:
            if save in rows:
                index = rows.index(save)
                rows[index:index + 1] = added
                return tree
    if when == "save_result" and save is not None:
        # Both reviews add one: a paired save-result addition, typed "save_result" (sw-monkey_style: Numbing Dose) or "save"
        # (sw-qiweaving: Solar Flare); only those rows count, whatever else the modifier carries.
        for addition in added:
            if addition.get("type") in ("save", "save_result"):
                for branch in ("on_fail", "on_success"):
                    save.setdefault(branch, []).extend(copy.deepcopy(addition.get(branch) or []))
        return tree
    if at_mark:
        # A mark-targeted modifier changes the moment the mark lands, not the ability's top level: on a miss
        # (or a save the mark sits past) the mark never lands and neither do its effects. No wanted mark in
        # this ability: fall through to the timing placements below.
        tree, placed = _insert_after_mark(tree, added, {_norm_name(name) for name in at_mark})
        if placed:
            return tree
    if when == "success" and contest is not None:
        contest.setdefault("on_success", []).extend(added)
    elif when == "hit" and attack is not None:
        attack.setdefault("on_hit", []).extend(added)
    elif when == "hit" and contest is not None:
        contest.setdefault("on_success", []).extend(added)
    elif when == "miss" and attack is not None:
        attack.setdefault("on_miss", []).extend(added)
    elif when == "failed_save" and save is not None:
        save["on_fail"].extend(added)
    elif when in ("hit", "success") and (attack is not None or save is not None):
        (attack.setdefault("on_hit", []) if attack is not None else save["on_fail"]).extend(added)
    elif when == "success":
        tree.extend(added)  # No check of its own: success means the ability was used.
    elif when in ("hit", "miss", "failed_save"):
        return []  # the ability has no hit / save for this modifier to ride on
    else:
        tree.extend(added)
        _ride_damage_branch(tree, added, save, attack)
    return tree


_DAMAGE_ROW_TYPES = ("damage", "extra_damage")


def _branch_deals_damage(rows: Any) -> bool:
    """Whether this outcome deals damage now, rather than registering a later rider.

    Roll modifiers need an independent damage packet; neither a deferred rider
    nor another flat roll modifier can supply the roll they modify.
    """
    from .roll_modifiers import is_roll_modifier

    for row in rows or ():
        if not isinstance(row, dict) or row.get("deferred") or row.get("applies_to") == "self":
            continue
        if row.get("type") in _DAMAGE_ROW_TYPES and not is_roll_modifier(row):
            return True
        # Delivery/conditional wrappers use ordinary nested effect lists. Their
        # packets remain eligible hosts; save/attack outcomes are placed below.
        if row.get("type") not in ("save", "attack") and _branch_deals_damage(row.get("effects")):
            return True
    return False


def _ride_damage_branch(tree: list[dict[str, Any]], added: list[dict[str, Any]],
                        save: dict[str, Any] | None, attack: dict[str, Any] | None) -> None:
    """Keep a modifier's own damage row on every printed outcome that damages.

    "add Proficiency Bonus to one damage roll" (Daemonic Augment) is typed ``when: "use"``, so its
    row lands on the top of the ability's effects. Most abilities damage whoever they reach, and
    there that is right. Conditional damage makes that roll only on its printed
    outcome. A deferred extra_damage instead registers a future trigger; it
    does not grant a damage roll on either outcome of the current save.

    Only the rows this modifier contributed (``added``) are moved, and only from the general
    ``tree.extend(added)`` landing the ``use`` timing produces. The ability's own rows are never
    touched, so unconditional damage, a printed self-cost that rides its own save (Star-Sundering
    Cut's "8d6 + your Cultivation Level"), and a top-level breach packet all keep firing exactly
    when the printed rules say they do -- unconditionally, once per activation, not once per
    creature that fails.

    Unconditional recipient damage takes precedence over conditional stages; a self-cost is not
    recipient damage. Modifier-owned self-costs also retain their original placement. Relocated
    rows carry damage_bonus_packet so attacks execute them as bonuses, not primary weapon damage.
    Alternative outcomes of one stage keep the bonus. When multiple stages can
    execute in sequence or one attack repeats, optional damage_bonus_group/stage metadata shares
    one activation-local roll across area recipients and prevents a later roll spending the same
    bonus again. The executor owns that general seam; no ability identity or persisted fight flag
    is involved.
    """
    rows = [row for row in added if isinstance(row, dict) and row.get("type") in _DAMAGE_ROW_TYPES
            and row.get("applies_to") != "self"]
    if not rows:
        return  # the modifier carries no damage of its own, so there is nothing to place
    carried = {id(row) for row in rows}
    if _branch_deals_damage([row for row in tree if id(row) not in carried]):
        return  # the bonus can ride an unconditional recipient packet, never a caster self-cost
    placements: list[tuple[list[dict[str, Any]], int, list[dict[str, Any]]]] = []
    # Snapshot holders before inserting rows, including nested and sequential attack/save stages.
    holders = [row for row in _walk(tree) if row.get("type") in ("save", "attack")]
    for stage, holder in enumerate(holders):
        branches = ("on_fail", "on_success") if holder.get("type") == "save" else ("on_hit", "on_miss")
        for branch in branches:
            # Native weapon/unarmed attacks may obtain their base dice from
            # typed.weapon without an explicit damage row. Match the executor's
            # implicit weapon-roll contract; condition-only Cultivation Attacks
            # and explicitly nondamaging attacks have no such roll to modify.
            implicit_weapon_hit = (holder.get("type") == "attack" and branch == "on_hit"
                                   and not holder.get("no_damage")
                                   and not str(holder.get("attack_kind") or "").startswith("cultivation"))
            if implicit_weapon_hit:
                holder.setdefault(branch, [])
            branch_rows = holder.get(branch)
            if not isinstance(branch_rows, list):
                continue
            if _branch_deals_damage(branch_rows) or implicit_weapon_hit:
                placements.append((branch_rows, stage, rows))
            elif branch == "on_success" and any(row.get("type") == "half_damage" for row in branch_rows):
                # The executor already halves plain damage riders from on_fail. Other damage
                # types need a success copy; never copy the plain rows a second time.
                extras = [row for row in rows if row.get("type") != "damage"]
                if extras and _branch_deals_damage(holder.get("on_fail")):
                    placements.append((branch_rows, stage, extras))
    if not placements:
        # "Add ... to one damage roll" cannot create a roll on a nondamaging
        # activation. Independent damage granted by a modifier keeps its own
        # packet; only roll modifiers with no immediate host are discarded.
        from .roll_modifiers import is_roll_modifier

        orphaned = {id(row) for row in rows if is_roll_modifier(row) and not row.get("deferred")}
        tree[:] = [row for row in tree if id(row) not in orphaned]
        return
    sequential = len({stage for _, stage, _ in placements}) > 1
    # A stable per-attachment namespace prevents two different modifiers sharing a roll slot.
    namespace = 1 + sum(bool(row.get("damage_bonus_group")) for row in _walk(tree))
    contribution_ids = {id(row): index for index, row in enumerate(rows)}
    for branch_rows, stage, contributions in placements:
        insert_at = next((index + 1 for index, row in enumerate(branch_rows)
                          if row.get("type") in _DAMAGE_ROW_TYPES and row.get("applies_to") != "self"), len(branch_rows))
        for row in contributions:
            bonus = copy.deepcopy(row)
            # Relocated contributions are bonus packets, never an attack's primary damage.
            # Keep their flat amounts and normal effect eligibility even without a base packet.
            bonus["damage_bonus_packet"] = True
            # Even one attack node can make several rolls (count/count_by_cl).
            bonus.update(damage_bonus_group=f"use_bonus:{namespace}:{contribution_ids[id(row)]}",
                         damage_bonus_stage=stage)
            if sequential:
                branch_rows.insert(insert_at, bonus)
                insert_at += 1
            else:
                branch_rows.append(bonus)
    tree[:] = [row for row in tree if id(row) not in carried]


def _attach_reaction_modifiers(generic_reactions: dict[str, dict[str, Any]], owned: list[str], mechanics: dict[str, Any],
                               automated: set[str], primary: str | None = None, pools: Any = None) -> tuple[list[dict[str, Any]], set[str]]:
    """Named modifiers onto a generic reaction (e.g. Draw Past / Hand on the Wrist -> Flowing Response,
    both ``when: success``): a generic reaction with no attack/save node of its own has nothing for
    ``_attach`` to ride the modifier's effects on, so "success" (the reaction firing) or "use" just
    means "append these effects to what it does" (owner 2026-09-25).  Returns (report rows, the
    modifier mechanic ids consumed here so apply_modifiers does not also try them against ``built``)."""
    if not generic_reactions:
        return [], set()
    by_name: dict[str, list[str]] = {}
    for feature_id, row in generic_reactions.items():
        by_name.setdefault(_norm_name(row["name"]), []).append(feature_id)
    report: list[dict[str, Any]] = []
    consumed: set[str] = set()
    for key in owned:
        mechanic = mechanics[key]
        modifier = mechanic.get("modifier")
        if not modifier or key in automated or mechanic["activation"].get("economy") in ("action", "bonus_action", "reaction"):
            continue
        if (modifier.get("scope") or "named") != "named":
            continue
        targets = list(dict.fromkeys(fid for name in modifier.get("targets") or [] for fid in by_name.get(_norm_name(name), [])))
        added = name_damage_effects(modifier.get("effects") or [], mechanic["name"])
        if not targets or not added:
            continue
        ways = [[{"resource_id": resource, "amount": amount} for resource, amount in costs]
                for _number, costs, _words in _modifier_payments(modifier, [], primary, pools) if costs] if primary and _pays(modifier) else []
        if ways:  # the talent's own cost is paid when the reaction runs it (combat/effect_kinds.py, folded from ext/paid_option; riders lane 2, 2026-09-29)
            added = [{"type": "paid_option", "talent": key, "name": mechanic.get("name"), "ways": ways,
                      "limit": modifier.get("limit"), "effects": added}]
        for feature_id in targets:
            row = generic_reactions[feature_id]
            # Unconditional geometry modifiers affect the reaction's trigger
            # reach as well as the typed context it later resolves.
            if modifier.get("add_range_ft") and not modifier.get("optional") and row.get("range_ft") is not None:
                row["range_ft"] = max(0, int(row["range_ft"]) + int(modifier["add_range_ft"]))

            def modified(effects):
                # Every retained mode owns its own attack/save tree. Apply the same
                # general modifier seam to manual choices and the automatic preset.
                has_hook = any(effect.get("type") in ("attack", "save") for effect in _walk(effects))
                return _attach(effects, copy.deepcopy(added), modifier.get("when") or "use") if has_hook else [*effects, *copy.deepcopy(added)]

            row["effects"] = modified(row["effects"])
            for mode in row.get("reaction_modes") or []:
                mode["effects"] = modified(mode["effects"])
        consumed.add(key)
        report.append({"id": key, "name": mechanic["name"], "when": modifier.get("when"), "optional": bool(modifier.get("optional")),
                       "precondition": modifier.get("precondition") or "", "targets": [generic_reactions[fid]["name"] for fid in targets],
                       "not_automated_targets": [], "applied": [generic_reactions[fid]["name"] for fid in targets], "variants": [],
                       "status": "applied"})
    return report, consumed


def _changed(effects: list[dict[str, Any]], modifier: dict[str, Any]) -> list[dict[str, Any]]:
    """General damage_die_steps maps old die sides to new sides, simultaneously.

    Only damage rows (including successful-save halves) change; healing and
    temporary HP keep their dice. CL tables preserve counts and level bounds.
    """
    tree = copy.deepcopy(effects)
    # A replacement changes only explicitly labelled effects, retaining damage
    # and unrelated passive riders. This also runs for composed augments.
    slot = modifier.get("replaces_effect_slot")
    if slot:
        def remove_slot(value):
            if isinstance(value, list):
                return [remove_slot(item) for item in value
                        if not (isinstance(item, dict) and item.get("effect_slot") == slot)]
            if isinstance(value, dict):
                return {key: remove_slot(item) for key, item in value.items()}
            return value
        tree = remove_slot(tree)
    for change in modifier.get("row_set") or ():  # {"type", "name"?, "set": {...}}: this modifier changes the ability's own rows
        for row in _every_row(tree):
            if row.get("type") == change["type"] and row.get("name") == change.get("name", row.get("name")):
                row.update(copy.deepcopy(change["set"]))
    if modifier.get("amount_plus"):  # "+PB damage/healing": the technique's first damage or healing grows by that much
        row = next((row for row in _walk(tree) if row.get("type") in ("damage", "extra_damage", "healing")), None)
        if row is not None:
            had = row.get("formula")
            row["formula"] = f"{had}+{modifier['amount_plus']}" if had not in (None, "none") else modifier["amount_plus"]
    for row in _walk(tree):
        if modifier.get("turns_plus") and row.get("type"):  # "+1 round": what lasts until somebody's next turn lasts one more
            from .typed_executor import _turn_edge

            if _turn_edge(row):
                row["turns"] = row.get("turns", 1) + modifier["turns_plus"]
        if modifier.get("duration_times") and row.get("duration"):
            row["duration"] = _longer(row["duration"], modifier)
        if modifier.get("wall") and row.get("wall"):  # {"hp": "cl", "length_ft": 5}: the wall it raises has that much more
            wall, more = row["wall"], modifier["wall"]
            if more.get("hp"):
                wall["object"] = {**wall["object"], "hp": f"{wall['object']['hp']}+{more['hp']}"}
            wall["length_ft"] = wall["length_ft"] + more.get("length_ft", 0)
        steps = modifier.get("damage_die_steps") or {}
        if steps and row.get("type") in ("damage", "extra_damage", "half_damage"):
            def sides(value):
                return int(steps.get(str(value), value))
            if isinstance(row.get("dice"), dict) and row["dice"].get("sides"):
                row["dice"]["sides"] = sides(row["dice"]["sides"])
            elif isinstance(row.get("dice"), str):
                row["dice"] = re.sub(r"(?<=d)\d+", lambda m: str(sides(m.group())), row["dice"])
            if row.get("dice_by_cl"):
                row["dice_by_cl"] = [[*band[:3], sides(band[3])] for band in row["dice_by_cl"]]
        among = modifier.get("damage_type_among")
        if modifier.get("damage_type") and row.get("type") in ("damage", "extra_damage") and not row.get("weapon_damage") \
                and (not among or set(among) & set(row.get("damage_types") or ())):
            kinds = modifier["damage_type"]  # one type, or a list of types the hit may take instead (Soul Venom Method)
            row["damage_types"] = list(kinds) if isinstance(kinds, (list, tuple)) else [kinds]
        if modifier.get("damage_type") and row.get("attack_types"):
            row["attack_types"] = [modifier["damage_type"]]
        if modifier.get("extra_attacks") and row.get("type") == "attack":
            row["count"] = int(row.get("count") or 1) + int(modifier["extra_attacks"])
        # A self-teleport's printed "range" is its own distance_ft, not the action's otherwise-unused range_ft
        # (_target_kind); a non-optional add_range_ft modifier (Extended Fold on Fold Step) was being marked
        # "applied" while never actually lengthening the teleport (worker w2-support 2026-09-28).
        if modifier.get("add_range_ft") and _is_self_teleport(row) and str(row.get("distance_ft") or "").isdigit():
            row["distance_ft"] = int(row["distance_ft"]) + int(modifier["add_range_ft"])
    return tree


def _meets_requirements(row: dict[str, Any], requires: dict[str, Any] | None) -> bool:
    """A modifier's typed ``target_requires`` (general; any modifier may carry it): {"min_range_ft": N} -- the technique's range is
    at least N feet (Distant Modulation: "an Aspect technique with a range of at least 10 feet"; self and touch are not);
    {"damage_types_any": [...]} -- one of its own (not weapon) damage rows deals one of these types (Retune Current)."""
    if not requires:
        return True
    if requires.get("concentration") and not ((row.get("typed") or {}).get("duration") or {}).get("concentration"):
        return False
    typed = row.get("typed") or {}
    if requires.get("joins_aspects") and not row["mechanic"].get("joins_aspects"):
        return False
    if requires.get("aspects") and typed.get("aspect") not in requires["aspects"] and system_of(str(typed.get("source"))) not in requires["aspects"]:
        return False
    if requires.get("has_area") and not typed.get("area"):
        return False
    if requires.get("min_area_ft") and int((typed.get("area") or {}).get("size_ft") or 0) < requires["min_area_ft"]:
        return False
    if requires.get("shape") and (typed.get("area") or {}).get("shape") != requires["shape"]:
        return False
    if requires.get("one_target") and (typed.get("area") or str(row["target_kind"]).upper() in ("SELF", "CELL")):
        return False
    if requires.get("lasts_minutes") and _minutes(typed.get("duration") or row["mechanic"].get("duration")) < requires["lasts_minutes"]:
        return False
    if requires.get("rolls") and not any(effect.get("type") in ("attack", "save") for effect in _walk(typed["effects"])):
        return False
    if requires.get("deals_damage") and not any(effect.get("type") in ("damage", "extra_damage") for effect in _walk(typed["effects"])):
        return False
    if requires.get("qi_powered") and not any(resource == RESOURCE_IDS["qi"] for resource, _ in row["costs"]):
        return False
    area = typed.get("area") or {}
    from_user = area.get("shape") in ("line", "cone") and not area.get("placed")  # its reach is the shape's length, not a range
    if requires.get("min_range_ft") is not None and (from_user or int(row.get("range_ft") or 0) < int(requires["min_range_ft"])):
        return False
    kinds = {str(kind).upper() for kind in requires.get("damage_types_any") or []}
    if kinds and not any(effect.get("type") in ("damage", "extra_damage") and not effect.get("weapon_damage")
                         and kinds & {str(kind).upper() for kind in effect.get("damage_types") or []}
                         for effect in _walk(row["typed"]["effects"])):
        return False
    return True


def _scope_filter_hits(selector: dict[str, Any], built: dict[str, dict[str, Any]]) -> list[str]:
    """Built abilities a ``scope_filter`` selects. A candidate qualifies when its typed attack has a configured flag,
    family, implement or weapon group, or its active technique belongs to a configured Aspect. ``attacks_only``
    narrows the Aspect match to techniques that make an attack (an Aspect's non-attack features are not hit-time
    targets); ``delivery`` ("melee", "ranged") narrows the weapons to those swung or shot. Native weapon actions are candidates too, so a weapon-delivered attack qualifies by its weapon group.
    The mechanic names and IDs remain in reviewed data."""
    from .event_filters import suits

    flags = set(selector.get("attack_flags") or ())
    families = set(selector.get("weapon_families") or ())
    groups = tuple(selector.get("weapon_groups") or ())
    implements = set(selector.get("implement_ids") or ())
    aspects = set(selector.get("aspect_ids") or ())
    attacks_only = bool(selector.get("attacks_only"))
    delivery = selector.get("delivery")

    def qualifies(row: dict[str, Any]) -> bool:
        typed = row.get("typed") or {}
        attacks = [e for e in _walk(typed.get("effects") or []) if e.get("type") == "attack"]
        item = typed.get("weapon") or row.get("weapon") or {}
        attack_match = any(e.get("attack_kind") in flags for e in attacks) or (
            bool(attacks) and isinstance(item, dict) and delivery in (None, item.get("attack_delivery")) and (item.get("weapon_family") in families
                or item.get("implement_id") in implements or suits(typed, set(groups))))
        aspect_match = bool(typed.get("effects")) and (not attacks_only or bool(attacks)) \
            and (row.get("mechanic") or {}).get("aspect_id") in aspects
        return attack_match or aspect_match

    return [key for key, row in built.items() if qualifies(row)]


def _resolve_targets(modifier: dict[str, Any], modifier_mechanic: dict[str, Any], built: dict[str, dict[str, Any]],
                     owned_by_name: dict[str, list[str]], mechanics: dict[str, Any],
                     option_index: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """(compiled abilities it changes, names it changes that are not compiled actions, e.g. reactions).
    A named target that is a "Choose one" ability (owner 2026-09-26) resolves to every one of its
    compiled option actions meeting ``target_requires`` (e.g. {"has_area": true}); ``option_index`` maps a mechanic id to its built keys."""
    if modifier.get("scope_kinds"):
        # Composable reach: each kind is matched on its own and the hits are unioned. A Daemonic Augment reaches a weapon
        # attack, an Unarmed Strike and any Aspect technique, so one scope string cannot name it.
        hits, elsewhere = [], []
        for kind in dict.fromkeys(modifier["scope_kinds"]):
            kind_hits, kind_elsewhere = _resolve_targets({**modifier, "scope": kind, "scope_kinds": None}, modifier_mechanic, built,
                                                         owned_by_name, mechanics, option_index)
            hits += kind_hits
            elsewhere += kind_elsewhere
        return list(dict.fromkeys(hits)), list(dict.fromkeys(elsewhere))
    scope = modifier.get("scope") or "named"
    # An Aspect talent's "any technique / any attack" modifier changes its own Aspect's abilities (owner
    # 2026-09-26 tournament check: Barrage's Battlefield Scavenger rode every Domain Armament use).
    home = modifier_mechanic.get("aspect_id")
    in_scope = (lambda row: row["mechanic"].get("aspect_id") == home) if home else (lambda row: True)
    if scope == "any_aspect_technique":
        # Typed flags (rider lane C11, Qiweaving Modulations): "any_aspect" -- the modifier changes a technique of any Aspect its
        # owner knows ("Apply Modulation: when you activate an Aspect technique you know"), not only its own Aspect's;
        # "target_requires" -- the printed condition on the technique it changes (_meets_requirements).
        reach = (lambda row: True) if modifier.get("any_aspect") else in_scope
        return [key for key, row in built.items() if (row["mechanic"].get("aspect_id") or modifier.get("any_feature")) and reach(row)
                and _meets_requirements(row, modifier.get("target_requires"))], []
    if scope == "any_attack":
        # "any_aspect" (as for any_aspect_technique) reaches every attack, including the core weapon and Unarmed Strike rows, which have no Aspect.
        # A weapon Aspect's own attacks are also those made with its weapons.
        reach = (lambda row: True) if modifier.get("any_aspect") else (lambda row: in_scope(row) or with_aspect_weapon(row["typed"], home))
        return [key for key, row in built.items() if reach(row) and any(e.get("type") == "attack" for e in _walk(row["typed"]["effects"]))], []
    if scope == "attack_or_aspect_technique":
        return _scope_filter_hits(modifier.get("scope_filter") or {}, built), []
    if scope == "any_save":
        if all(isinstance(e, dict) and e.get("applies_to") == "self" for e in modifier.get("effects") or [{}]):
            # About the character's own saves (Meridian Reinforcement's advantage against poison, Broken Gourd
            # Recovery's reroll), not the techniques that force one (owner 2026-09-26 tournament: it rode every
            # Iron Voice and Wind Lash as a GM note).
            return [], []
        return [key for key, row in built.items() if in_scope(row) and any(e.get("type") == "save" for e in _walk(row["typed"]["effects"]))], []
    hits, elsewhere = [], []
    for target in modifier.get("targets") or []:
        candidates = owned_by_name.get(_norm_name(target), [])
        same_aspect = [key for key in candidates if mechanics[key].get("aspect_id") == modifier_mechanic.get("aspect_id")]
        not_owned = not candidates and home and any(row.get("aspect_id") == home and _norm_name(row.get("act_name") or row.get("name")) == _norm_name(target)
                                                          for row in mechanics.values())  # it means an ability of that name, which this character does not have
        if not candidates and home and not not_owned:
            # A printed short name ("a Shove" for Brutal Shove; "Mist Basin" for Basin: Mist): the one ability of the
            # talent's own Aspect whose name holds all of its words (owner 2026-09-27, the talent-category audit).
            words = set(_norm_name(target).split())
            near = [key for key, row in built.items() if row["mechanic"].get("aspect_id") == home and words and not row.get("way_of")
                    and words <= set(_norm_name(row["name"]).split())]
            if len({_norm_name(built[key]["name"].split(" (")[0]) for key in near}) == 1:  # "Medicinal Smoke (1 Reagent Stock)" is the same ability
                hits += [*near, *(key for key, row in built.items() if row.get("way_of") in near)]  # each way to pay it changes alike
                continue
        if not candidates:
            # A printed target that names a mark, not an ability ("when you apply Shadow Mark"): it changes every
            # compiled action of the talent's own Aspect whose effects apply that named mark.
            mark_hits = [key for key, row in built.items()
                         if (not home or (row.get("mechanic") or {}).get("aspect_id") == home)
                         and any(e.get("type") == "mark" and _norm_name(e.get("mark")) == _norm_name(target)
                                 for e in _walk((row.get("typed") or {}).get("effects") or []))]
            if mark_hits:
                for key in mark_hits:
                    for built_key in option_index.get(key, [key]):
                        (hits if built_key in built else elsewhere).append(built_key)
                continue
        for key in same_aspect or candidates:
            for built_key in option_index.get(key, [key]):
                (hits if built_key in built else elsewhere).append(built_key)
    # A named modifier may also carry a scope_filter for the native attacks its names do not reach (a weapon-delivered
    # attack through a qualifying sword): both sets are targets, and the names keep their own routing.
    if modifier.get("scope_filter"):
        hits += _scope_filter_hits(modifier["scope_filter"], built)
    return [key for key in dict.fromkeys(hits) if _meets_requirements(built[key], modifier.get("target_requires"))], list(dict.fromkeys(elsewhere))


MAX_VARIANTS_PER_BROAD_MODIFIER = 3
_DRAWBACK_TYPES = {"attack_modifier", "damage_modifier", "speed", "ac_bonus"}


def _minutes(duration: Any) -> int:
    """How long a printed duration is, in whole minutes; 0 for one that ends sooner or is not counted in time."""
    duration = {"kind": duration} if isinstance(duration, str) else duration or {}
    return 1 if duration.get("kind") == "one_minute" else int(duration.get("amount") or 1) * {"minutes": 1, "hours": 60}.get(duration.get("kind"), 0)


def _longer(duration: Any, modifier: dict[str, Any]) -> Any:
    """``duration_times``: a duration of a minute or more is that many times as long, up to ``duration_most`` minutes;
    ``"step"``: 1 minute becomes 10, 10 minutes an hour and an hour a day."""
    now, times = _minutes(duration), modifier["duration_times"]
    longer = {1: 10, 10: 60, 60: 1440}.get(now, now) if times == "step" else min(now * times, max(now, modifier.get("duration_most") or 10 ** 6))
    return duration if longer == now else {**(duration if isinstance(duration, dict) else {}), "kind": "minutes", "amount": longer}


def _measured(modifier: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """The words of a modifier that depend on the ability it changes, as plain feet and minutes: ``range_times``, ``area_grows``
    (one dimension: {"times": 1.5} or {"<shape>": feet, "other": feet}, by whole 5 feet) and ``duration_times``."""
    typed, words = base["typed"], {}
    if modifier.get("range_times"):
        words["add_range_ft"] = int(base["range_ft"] or 0) * (modifier["range_times"] - 1)
    if modifier.get("area_grows"):
        grows, area = modifier["area_grows"], typed.get("area") or {}
        words["add_area_ft"] = max(5, int(area.get("size_ft") or 0) * (grows["times"] - 1) // 5 * 5) if grows.get("times") \
            else grows.get(area.get("shape"), grows["other"])
        words["add_area_ft"] = int(words["add_area_ft"])
    if modifier.get("duration_times"):
        words["duration"] = _longer(typed.get("duration") or base["mechanic"].get("duration"), modifier)
    return {**modifier, **words}


def _grow_area(typed: dict[str, Any], modifier: dict[str, Any]) -> None:
    """add_area_ft grows an existing area and area_times multiplies its size and width, preserving shape/other fields.

    It does not create an area on a single-target action. Explicit zone specs
    follow the same growth so persistent effects agree with targeting geometry.
    ``add_area_ft`` may differ by shape ({"line": 20, "any": 10}).
    """
    more, times = modifier.get("add_area_ft") or 0, int(modifier.get("area_times") or 1)
    if not more and times == 1:
        return
    for key in ("area", "zone_spec"):
        area = typed.get(key)
        if isinstance(area, dict) and area.get("size_ft"):
            feet = more.get(area.get("shape"), more["any"]) if isinstance(more, dict) else int(more)
            typed[key] = {**area, "size_ft": int(area["size_ft"]) * times + feet,
                          **({"size_ft_by_cl": [[low, high, size * times + feet] for low, high, size in area["size_ft_by_cl"]]} if area.get("size_ft_by_cl") else {}),
                          **({"width_ft": int(area["width_ft"]) * times} if area.get("width_ft") else {})}


def _ability_of(built: dict[str, dict[str, Any]], key: str) -> str:
    """The ability a compiled row belongs to: each option of a "Choose one" and each way to pay is a row of its own."""
    return built[key]["typed"].get("option_of") or built[key].get("way_of") or key


def _pays(modifier: dict[str, Any]) -> bool:
    """A modifier with CP/Focus/alternative costs, or a named-pool ``replace_cost``."""
    return bool(modifier.get("extra_cp") or modifier.get("martial_focus") or modifier.get("cost") or modifier.get("replace_cost"))


def _free_and_harmless(modifier: dict[str, Any], spend: list[tuple[str, int]]) -> bool:
    """An option with no cost, no condition and no downside is simply always used (owner 2026-09-25:
    a separate "+ X" choice that is always better is clutter)."""
    if spend or _pays(modifier) or modifier.get("precondition") or modifier.get("one_a_turn"):
        return False  # "once a turn" is only kept on a choice: folded in, it would change every use
    # Replacing an effect removes part of the printed ability. Even when the
    # replacement is beneficial and costs nothing, choosing it is meaningful:
    # optional replacements must leave the original ability available.
    if str(modifier.get("when") or "").startswith("replace_"):
        return False
    if modifier.get("damage_type") or modifier.get("area_size_ft") or modifier.get("add_area_ft") or modifier.get("row_set"):
        return False  # a real choice (e.g. cold instead of fire against a resistant foe)
    for row in _walk(modifier.get("effects") or []):
        if row.get("type") in _DRAWBACK_TYPES and int(row.get("flat") or 0) < 0:
            return False
        if row.get("applies_to") == "self" and row.get("type") in ("damage", "condition", "forced_movement"):
            return False
    return True


def _resource_spend(modifier: dict[str, Any], mechanic: dict[str, Any], foundation_resource: dict[str, Any] | None) -> list[tuple[str, int]]:
    """A cost printed in the modifier's condition or text ("Requires 1 Mirror Trace") becomes a real cost."""
    if not _named_list(foundation_resource):
        return []
    description = mechanic.get("description")
    text = " ".join([str(modifier.get("precondition") or ""), *(description if isinstance(description, list) else [str(description or "")])])
    for row in _named_list(foundation_resource):
        match = re.search(rf"(?:spend|requires?|expend)\s+(\d+)\s+{re.escape(row['name'])}", text, re.I)
        if match:
            return [(row["resource_id"], int(match.group(1)))]
    return []


def _modifier_spend(key: str, modifier: dict[str, Any], mechanic: dict[str, Any],
                    foundation_resource: dict[str, Any] | None) -> list[tuple[str, int]]:
    """What using a modifier costs: the resource it prints, and, when its talent or feature is limited to a scene, a day,
    a week or a rest (``_fight_limited``), the one use per fight.  Any cost makes a modifier its own choice rather than
    an always-on part of the ability it changes, so a limited one is chosen and spent, never applied on every use
    (Soul Severance's Stun rode every Iron Fist hit).  Its variants share the one counter, whichever ability they change."""
    spend = _resource_spend(modifier, mechanic, foundation_resource)
    return [*spend, _uses_of(key)[1]] if _fight_limited(mechanic) else spend


def _modifier_payments(modifier: dict[str, Any], base_costs: list[tuple[str, int]], primary: str,
                       pools: Any, foundation_resource: Any = None) -> list[tuple[int, list[tuple[str, int]], str]]:
    """Every distinct way to pay a modifier's own cost on top of its ability's, as (the printed alternative's number, the
    variant's full costs, what the modifier itself costs in words).

    The user pays ONE printed alternative: "spend 1 CP, 1 Stamina, or expend Martial Focus" is three choices, not the price
    of all three (sw-athletics report 2026-09-28: Hook the Giant's Knee cost Stamina 2 AND Martial Focus).  ``cost`` is the
    authority's own shape for this -- a list of alternatives, each a list of {"resource", "amount"} parts, "cp" being
    whichever Path pool pays this ability -- and each alternative becomes its own variant row, which is how a fight offers
    the choice (the player picks a row; the AI's ordinary scoring picks an affordable, cheap one) without the engine's
    all-or-nothing cost payment (gate2_engine._spend_costs) having to know about alternatives.  A way to pay that needs a
    pool the character does not have is not theirs to choose, and two alternatives that land on the same cost for this
    character (a Body Path's "1 CP" and "1 Stamina") are one.  A modifier with no ``cost`` pays what its two flags say
    (extra_cp and martial_focus), together, as it always did."""
    # General typed named-pool substitution, before affordability/payment. Each
    # replace_cost row names from/to pools and an integer amount; missing pools
    # or an insufficient printed base cost make that variant unavailable. This
    # can represent any prepared stock/token alternative, without engine edits.
    base_costs = list(base_costs)
    for replacement in modifier.get("replace_cost") or []:
        old = _named_match(str(replacement["from"]), foundation_resource)
        new = _named_match(str(replacement["to"]), foundation_resource)
        amount = int(replacement["amount"])
        if old is None or new is None or amount <= 0 or sum(due for resource, due in base_costs if resource == old[0]["resource_id"]) < amount:
            return []
        remaining = amount
        changed = []
        for resource, due in base_costs:
            taken = min(due, remaining) if resource == old[0]["resource_id"] else 0
            remaining -= taken
            if due > taken:
                changed.append((resource, due - taken))
        new_id = new[0]["resource_id"]
        if any(resource == new_id for resource, _due in changed):
            base_costs = [(resource, due + amount if resource == new_id else due) for resource, due in changed]
        else:
            base_costs = [*changed, (new_id, amount)]
    focus = RESOURCE_IDS["martial_focus"]
    pool = next((resource for resource, _ in base_costs if resource in RESOURCE_IDS.values() and resource != focus), RESOURCE_IDS[primary])

    def add(costs: list[tuple[str, int]], resource: str, amount: int) -> list[tuple[str, int]]:
        if resource == focus:
            return costs if any(paid == focus for paid, _ in costs) else [*costs, (focus, amount)]
        if any(paid == resource for paid, _ in costs):
            # A discount never takes a price below 1 ("reduce the CP cost by 1 (min 1)").
            return [(paid, max(due + amount, min(due, 1)) if paid == resource else due) for paid, due in costs]
        return [*costs, (resource, amount)]

    alternatives = modifier.get("cost")
    if not alternatives:
        costs = add(list(base_costs), pool, int(modifier["extra_cp"])) if modifier.get("extra_cp") else list(base_costs)
        return [(0, add(costs, focus, 1) if modifier.get("martial_focus") else costs, "")]
    payments: list[tuple[int, list[tuple[str, int]], str]] = []
    seen: set[tuple[tuple[str, int], ...]] = set()
    for number, alternative in enumerate(alternatives):
        costs, paid, usable = list(base_costs), [], True
        for part in alternative:
            name, amount = part.get("resource"), part.get("amount")
            if name == "cp":
                resource = pool
            elif name == "martial_focus" or name == primary or name in pools:
                resource = RESOURCE_IDS.get(str(name))
            else:
                # A named pool the character owns ("1 Devoured Essence"): the authority spells the resource id with
                # underscores, the character's pool carries the printed name, so the printed-cost matcher resolves it.
                # An unowned pool still resolves to None (unavailable).
                named = _named_match(str(name).replace("_", " "), foundation_resource)
                resource = named[0]["resource_id"] if named else None
            if resource is None or amount is None:
                usable = False
                break
            costs, paid = add(costs, resource, int(amount)), [*paid, (resource, int(amount))]
        if usable and tuple(sorted(costs)) not in seen:
            seen.add(tuple(sorted(costs)))
            payments.append((number, costs, _way_words(paid, foundation_resource)))
    return payments


def modifier_adds_something(modifier: dict[str, Any] | None) -> bool:
    if not modifier:
        return False
    return bool(modifier.get("effects") or modifier.get("damage_type") or modifier.get("damage_type_among") or modifier.get("add_range_ft") or modifier.get("range_ft")
                or modifier.get("range_ft_by_cl")
                or modifier.get("area_size_ft") or modifier.get("add_area_ft") or modifier.get("damage_die_steps")
                or modifier.get("extra_attacks") or modifier.get("economy") or modifier.get("row_set")
                or any(modifier.get(word) for word in ("range_times", "area_grows", "duration_times", "wall", "dc_plus", "attack_plus",
                                                      "amount_plus", "turns_plus", "counter_disadvantage")))


def apply_modifiers(built: dict[str, dict[str, Any]], owned: list[str], mechanics: dict[str, Any],
                    primary: str, pools: Any, automated: set[str] = frozenset(),
                    foundation_resource: dict[str, Any] | None = None,
                    option_index: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:

    for row in built.values():
        row["variants"] = []
    owned_by_name: dict[str, list[str]] = {}
    for key in owned:
        owned_by_name.setdefault(_norm_name(mechanics[key].get("act_name") or mechanics[key].get("name")), []).append(key)
    report: list[dict[str, Any]] = []
    total = 0
    chosen: dict[str, int] = {}  # modifier choices on each ability: the ways to pay one choice are rows of it, not more choices
    # Named modifiers first, so a broad one ("any Aspect technique") cannot crowd them out.
    # A feature with its own building block (e.g. Qi Technique Potency, the automatic reactions) is
    # already applied by the engine; it is not also a modifier.
    ordered = sorted((key for key in owned if mechanics[key].get("modifier") and key not in automated
                      and (mechanics[key]["activation"].get("economy") not in ("action", "bonus_action", "reaction")
                           or mechanics[key]["name"] in (mechanics[key]["modifier"].get("targets") or [])  # its own paid extra (an Overheat)
                           or mechanics[key]["modifier"].get("standing"))),  # a form or a rite that also changes other abilities
                     key=lambda key: ((mechanics[key]["modifier"].get("scope") or "named") != "named", key))
    resolved_options = option_index or {}
    work: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = []  # (choice key, modifier id, mechanic, modifier)
    categories = {key: _one_per(key, mechanics[key]) for key in ordered}
    for key in ordered:
        modifier = mechanics[key]["modifier"]
        mechanic = {**mechanics[key], "name": modifier.get("name") or mechanics[key]["name"]}
        category = categories[key]
        if category and (modifier.get("optional") or list(categories.values()).count(category) > 1) or modifier.get("user_requires_state"):
            # Printed "may", one of several of its category per use, or only while its user is in a state: a choice, never always-on (docket 2026-09-28).
            first = category and next((k for k in ordered if categories[k] == category and not mechanics[k]["modifier"].get("optional")), None)
            modifier = {**modifier, "_choice": True, "_one_of": category, "_starts_on": key == first}
        menu = modifier.get("options") or []
        if not menu:
            work.append((key, key, mechanic, modifier))
            continue
        # A modifier whose printed text is a menu (Daemonic Augment: add PB to one damage roll, or Disadvantage
        # on one Concentration save, or 5 more feet of movement): one choice per option, never all at once
        # and never merged in always-on, since picking is the rule (owner 2026-09-26).
        for index, option in enumerate(menu):
            # A menu option may carry its own modifier fields (geometry, dice,
            # timing, etc.). Absent this optional overlay, legacy menus retain
            # their shared fields and append only the option's effects.
            selected = {**modifier, **(option.get("modifier") or {})}
            work.append((f"{key}#opt{index}", key, {**mechanic, "name": _option_name(mechanic["name"], option["label"])},
                         {**selected, "effects": [*(selected.get("effects") or []), *(option.get("effects") or [])], "options": None, "_choice": True,
                          **({"limit": option["limit"]} if option.get("limit") else {})}))  # "You can use Weighted Knot only once per round": one option's limit
    # Always-on modifiers first: an optional choice copies the ability as it stands, so one processed before a later
    # always-on modifier missed it (Astra's audit, 2026-09-26). Stable, so the order is otherwise unchanged.
    def _is_choice(row: tuple[str, str, dict[str, Any], dict[str, Any]]) -> bool:
        _choice_key, choice_id, choice_mechanic, choice_modifier = row
        spend = _modifier_spend(choice_id, choice_modifier, choice_mechanic, foundation_resource)
        return bool((choice_modifier.get("optional") and not _free_and_harmless(choice_modifier, spend)) or _pays(choice_modifier)
                    or spend or choice_modifier.get("_choice"))

    work.sort(key=_is_choice)
    for choice_key, key, mechanic, modifier in work:
        targets, elsewhere = _resolve_targets(modifier, mechanic, built, owned_by_name, mechanics, resolved_options)
        # A target may be one option of a "Choose one" ability (owner 2026-09-26): its built row's own
        # name ("Ability: Option") is always right, unlike ``mechanics[t]`` which has no such key.
        entry = {"id": key, "name": mechanic["name"], "when": modifier.get("when"), "optional": bool(modifier.get("optional") or modifier.get("_choice")),
                 "precondition": modifier.get("precondition") or "", "targets": list(dict.fromkeys(built[t]["name"] for t in targets if not built[t].get("way_of"))),
                 "not_automated_targets": [mechanics[t]["name"] for t in elsewhere], "applied": [], "variants": []}
        report.append(entry)
        if not modifier_adds_something(modifier) and not modifier.get("extra_cp") and not modifier.get("cost"):
            entry["status"] = "nothing typed to add"
            continue
        gate = f"{key}" if modifier.get("limit") in ("once_per_turn", "once_per_round") else None
        gate_fields = {"modifier_once": gate} if gate else {}
        if gate and modifier.get("limit") == "once_per_turn":
            from .turn_uses import modifier_period
            gate_fields["modifier_once_period"] = modifier_period(mechanic, modifier)
        if gate and modifier.get("limit") == "once_per_round":
            gate_fields["modifier_once_period"] = "round"
        # A "deals <type> damage" precondition (Cutting Wind) must survive the merge below: a
        # non-optional modifier's rows fold into its ability, and the precondition used to be
        # dropped there, so they fired on any hit. Stamp the gate on the rows instead.
        dealt = _dealt_damage_type(modifier.get("precondition"))
        dealt_fields = {"requires_dealt_damage_type": dealt} if dealt else {}
        added = [{**row, **gate_fields, **dealt_fields, "source_modifier": key} for row in name_damage_effects(modifier.get("effects") or [], mechanic["name"].split(":", 1)[0])]
        # Targets that name a mark, not an ability (the _resolve_targets mark seam): their effects ride where
        # the mark lands in each ability, not at its top level. A target naming a real ability never does this.
        at_mark = [t for t in modifier.get("targets") or [] if not owned_by_name.get(_norm_name(t))] or None
        spend = _modifier_spend(key, modifier, mechanic, foundation_resource)
        optional = (bool(modifier.get("optional")) and not _free_and_harmless(modifier, spend)) \
            or _pays(modifier) or bool(spend) or bool(modifier.get("_choice"))
        broad = (modifier.get("scope") or "named") != "named"
        if broad and optional and not modifier.get("all_targets"):
            # One choice per ability for a modifier of every technique clutters the bar: the strongest few (the options of one
            # ability, and the ways to pay it, are one of them).
            ranked = sorted(targets, key=lambda t: -_expected_damage(built[t]["typed"]["effects"], built[t]["typed"].get("numbers") or {}, source=t))
            strongest = list(dict.fromkeys(_ability_of(built, t) for t in ranked))[:MAX_VARIANTS_PER_BROAD_MODIFIER]
            targets = [t for t in ranked if _ability_of(built, t) in strongest]
        decided: dict[str, bool] = {}  # per ability: whether this modifier still has room on it (the ways to pay it share the answer)
        counted: set[str] = set()
        for target in targets:
            base = built[target]
            family = base.get("way_of") or target
            # A range augmentation can increase at a printed CL threshold (Distant Modulation).
            modifier = _measured(copy.deepcopy(modifier), base)
            for low, high, feet in modifier.get("add_range_ft_by_cl") or []:
                if int(low) <= int((base["typed"].get("numbers") or {}).get("cl") or 1) <= int(high):
                    modifier["add_range_ft"] = int(feet)
            if modifier.get("damage_type_among"):  # another type on the list that a technique of the character's other Aspects deals
                dealt = {str(kind).lower() for row in built.values() if row["mechanic"].get("aspect_id") not in (None, base["mechanic"].get("aspect_id"))
                         for effect in _walk(row["typed"]["effects"]) if effect.get("type") in ("damage", "extra_damage") for kind in effect.get("damage_types") or ()}
                modifier["damage_type"] = [kind for kind in modifier["damage_type_among"] if kind in dealt]
                if not modifier["damage_type"]:
                    continue
            folded, added_for_target = _fold_zone_record_fields(base["typed"]["effects"], added)
            effects = _attach(folded, added_for_target, modifier.get("when") or "use", zone_saves=not broad, at_mark=at_mark) if added_for_target else folded
            # An ability whose effect is its area (Darkness) has no typed effects, yet an augment still changes it: its
            # size, range, duration or cost (owner 2026-09-27).
            if not effects and not (optional and (modifier.get("economy") or modifier.get("area_size_ft") or modifier.get("add_area_ft") or modifier.get("add_range_ft") or modifier.get("duration") or modifier.get("row_set") or _augment_traits(key, modifier))):
                continue
            effects = _changed(effects, modifier)
            if not optional:
                base["typed"]["effects"] = effects
                base["modifiers"].append(key)
                if not base.get("way_of"):
                    entry["applied"].append(base["name"])
                # A non-optional add_range_ft modifier (Distant Tamer on Beast Tamer; Extended Fold on the
                # self-teleport Fold Step) was marked "applied" while never actually widening the ability's own
                # range_ft -- the field gate4_engine.py and every range check actually reads (worker w2-support
                # 2026-09-28). Self-teleport also needs its effect's own distance_ft bumped (done in _changed above).
                base["range_ft"] = _absolute_range(modifier, base.get("range_ft"), base["typed"])
                if modifier.get("add_range_ft") and base.get("range_ft"):
                    base["range_ft"] = int(base["range_ft"]) + int(modifier["add_range_ft"])
                    if base["typed"].get("range_ft"):  # the typed copy too (fight audit 2026-09-29: action 70 ft, typed 60 ft)
                        base["typed"]["range_ft"] = int(base["typed"]["range_ft"]) + int(modifier["add_range_ft"])
                _modifier_area_duration(modifier, base["typed"])
                _grow_area(base["typed"], modifier)
                continue
            if added and all(_rides_on_harm(row) for row in added) and not _strikes(folded):
                continue  # "+PB damage" on a technique that harms nobody
            if family not in decided:
                decided[family] = bool(modifier.get("all_targets")) or (chosen.get(family, 0) < MAX_VARIANTS_PER_ABILITY and total < MAX_VARIANTS)
            if not decided[family]:
                entry.setdefault("capped", []).append(base["name"])
                continue
            payments = _modifier_payments(modifier, list(base["costs"]), primary, pools, foundation_resource)
            if not payments:
                continue  # an unavailable substitution must not consume variant capacity
            typed = {**base["typed"], "effects": effects,
                     "variant_of": base["action_id"], "modifier": {"id": key, "name": mechanic["name"], "precondition": modifier.get("precondition") or ""}}
            # An optional replacement is printed as the base ability with part of it swapped out, so the
            # variant inherits rules text describing the part that is now gone. Record the trade here (once,
            # from the two effect trees) for combat/ext/replacement_variants.py to present and the AI to score.
            replacement = _replacement_summary(folded, effects, modifier.get("when"))
            if replacement:
                typed["replacement"] = {**replacement, "base_name": base["name"]}
            range_ft, economy, traits = _optional_variant_fields(base, typed, modifier, key)
            target_kind = modifier.get("target_kind") or base["target_kind"]
            if ((range_ft, economy, target_kind) == (base["range_ft"], base["economy"], base["target_kind"]) and not _cheaper(modifier)
                    and all(value == base["typed"].get(name) for name, value in typed.items() if name not in _VARIANT_LABELS)):
                entry.setdefault("unchanged", []).append(base["name"])
                continue  # it would cost more and do what the ability does already
            # A paid menu of additive effects changes no targeting or delivery. Keep the choices
            # on the ability, not a copy of the whole ability per effect and payment.
            menu = mechanics[key]["modifier"]
            if (menu.get("all_targets") and menu.get("options") and menu.get("cost") and menu.get("when") == "use"
                    and not any(o.get("modifier") for o in menu["options"])):
                choices = base["typed"].setdefault("use_modifiers", {}).setdefault(key, {
                    "name": mechanics[key]["name"], "payments": [cost_delta([*costs, *spend], base["costs"]) for _, costs, _ in payments],
                    "options": []})
                choices["options"].append({"label": mechanic["name"], "effects": added})
                entry["applied"].append(base["name"])
                continue
            for row, (way, costs, paying) in enumerate(payments):
                # The first way to pay keeps the name and id the modifier's variant always had; each other is "... (2 Stamina)".
                variant_id = f"{base['action_id']}+{hashlib.sha256((choice_key + (f'#pay{way}' if way else '')).encode('utf-8')).hexdigest()[:10]}"
                choices = [choice("modifier:" + key, choice_key, mechanic["name"],
                                  cost_delta([*payments[0][1], *spend], base["costs"]))]
                if row:
                    choices.append(choice("payment", str(way), f"Pay {paying}",
                                          cost_delta(costs, payments[0][1])))
                identity = variant(base["action_id"], base["name"], choices)
                base["variants"].append({**base, "action_id": variant_id, "name": f"{base['name']} + {mechanic['name']}" + (f" ({paying})" if row else ""),
                                         "variant": identity,
                                         "costs": [*costs, *spend], "typed": typed if not row else copy.deepcopy(typed), "range_ft": range_ft,
                                         "target_kind": target_kind,
                                         "variants": [], "economy": economy,
                                         "_compose": {"key": key, "choice": choice_key, "name": mechanic["name"], "added": added, "when": modifier.get("when") or "use",
                                                      "modifier": modifier, "spend": spend, "traits": traits, "at_mark": at_mark}})
                entry["variants"].append(variant_id)
            if family not in counted:  # one choice on the ability, however many ways it can be paid
                counted.add(family)
                chosen[family] = chosen.get(family, 0) + 1
                total += 1
        entry["status"] = "applied" if entry["applied"] or entry["variants"] else ("reaction or passive target" if elsewhere else "no matching ability")
    for base in built.values():
        from .critical_attacks import capture
        capture(base)
        _augment_combinations(base, primary)
        from .recipe_options import compose_payment_variants
        compose_payment_variants(base,
            lambda modifier, costs: _modifier_payments(modifier, costs, primary, pools, foundation_resource),
            _compose_recipe_modifier)
    return report


def _strikes(effects: list[dict[str, Any]]) -> bool:
    """Whether these effects harm somebody, at once or through an area they leave."""
    return any(row.get("type") in ("attack", "save", "damage", "extra_damage", "periodic_damage_state") or any(_strikes(trigger.get("effects")) for trigger in row.get("triggers") or ()) for row in _walk(effects))


def _rides_on_harm(row: dict[str, Any]) -> bool:
    """Whether a modifier's row only changes the harm its technique does."""
    return row.get("applies_to") == "target" and (row.get("type") in ("extra_damage", "ignore_resistance") or (row.get("roll_target") or {}).get("kind") == "concentration")


def _option_name(name: str, label: str) -> str:
    """The button of one option: "Buttress (Bonus Action)" where the label says the ability's name itself."""
    return label if label.startswith(name) else f"{name}: {label}"


_VARIANT_LABELS = {"variant_of", "modifier", "augments"}  # what a variant is called, not what it does


def _cheaper(modifier: dict[str, Any]) -> bool:
    return int(modifier.get("extra_cp") or 0) < 0 or bool(modifier.get("replace_cost"))


def _absolute_range(modifier: dict[str, Any], range_ft: Any, typed: dict[str, Any]) -> Any:
    """An absolute range_ft replacement ("increase the range to 120 feet" -- Tremor Listening).

    The one place an absolute replacement is applied, for both the non-optional
    modifier (in place on the base) and the optional variant. It replaces the
    ability's own range outright where add_range_ft only ever adds to it, and it
    writes the typed copy too, so the engine's range check and the typed record
    agree. An ability with no range of its own is left alone.
    """
    if not (modifier.get("range_ft") and range_ft):
        return range_ft
    replaced = int(modifier["range_ft"])
    typed["range_ft"] = replaced
    return replaced


def _state_range(typed: dict[str, Any], range_ft: int) -> None:
    """A range printed on the ability grows with it; a melee weapon attack prints none, and a longer reach leaves it melee."""
    if typed.get("range_ft") is not None or not typed.get("weapon"):
        typed["range_ft"] = range_ft


def _optional_variant_fields(base, typed, modifier, key):
    """Geometry, duration and economy shared by single and recipe-paired modifiers.

    ``typed`` is a private copy with the modifier's effects already attached and
    transformed; the caller keeps ownership of payment and selection metadata.
    """
    range_ft = _absolute_range(modifier, base['range_ft'], typed)
    if modifier.get('add_range_ft') and range_ft:
        range_ft = int(range_ft) + int(modifier['add_range_ft'])
        _state_range(typed, range_ft)
    range_ft = _reach_fields(modifier, typed, range_ft, (typed.get('numbers') or {}).get('cl'))
    if modifier.get('object_recipient'):
        typed['object_recipient'] = True
    _modifier_area_duration(modifier, typed)
    _grow_area(typed, modifier)
    traits = _augment_traits(key, modifier)
    if traits:
        typed['duration'] = _augmented_duration(typed.get('duration') or base['mechanic'].get('duration') or {}, traits)
        typed['augments'] = [*(typed.get('augments') or []), key]
    economy = modifier.get('economy') or base['economy']
    if economy == 'faster':  # an Action becomes a Bonus Action, a Bonus Action no action at all
        economy = {'action': 'bonus_action'}.get(base['economy'], 'no_action')
    return range_ft, economy, traits


def _compose_recipe_modifier(variant, part):
    """Apply the full substitution modifier after the other selected modifier."""
    modifier = part['modifier']
    typed = copy.deepcopy(variant['typed'])
    original_effects = typed['effects']
    typed['effects'] = _changed(_attach(original_effects, part['added'], part['when'],
                                        zone_saves=(modifier.get("scope") or "named") == "named",
                                        at_mark=part.get("at_mark")), modifier)
    range_ft, economy, _traits = _optional_variant_fields(variant, typed, modifier, part['key'])
    return {'typed': typed, 'range_ft': range_ft, 'economy': economy}


def _printed_attack_ranges(typed: dict[str, Any], mechanic: dict[str, Any]) -> None:
    """Keep declared normal/long ranges independently of weapon delivery.

    Any reviewed action can declare a positive ``range.feet/long_feet`` pair.
    Its public range still covers the long range; these typed fields let the
    executor apply long-range disadvantage. Absent a pair this is inert.
    """
    ranges = mechanic.get('range') or {}
    normal, long = ranges.get('feet'), ranges.get('long_feet')
    normal = next((int(value) for low, high, value in ranges.get('feet_by_cl') or []
                   if int(low) <= int((typed.get('numbers') or {}).get('cl') or 1) <= int(high)), normal)
    if type(normal) is int and type(long) is int and 0 < normal < long:
        typed.update(range_ft=normal, long_range_ft=long)


def _target_mark(typed: dict[str, Any], mechanic: dict[str, Any]) -> None:
    """A printed target that must already bear its user's mark (sw-athletics review 2026-09-28, Close Haft Strike: "When a
    creature within your reach has Bite from you, you may ... as a Bonus Action"; Lodged Axe Pull: "While the Bite lasts"):
    the mechanic's ``target.requires_mark`` becomes the same ``target_requires_mark`` a modifier's variant may carry
    (_reach_fields), which _action_definition turns into the engine's ``target_requires_condition``. ``target.inside`` names an
    area of its user the target must stand in (recipients.allowed). ``within_sense`` limits reach, e.g. "blindsight"."""
    if isinstance(mechanic.get("lent_to"), dict) and not mechanic.get("form_of"):
        typed["lent"] = mechanic["lent_to"]
    target = mechanic.get("target")
    if not isinstance(target, dict):  # "self", "ally": says whom, and no more
        return
    if target.get("within_sense"):
        typed["within_sense"] = target["within_sense"]
    if target.get("inside"):  # "one creature inside your array" (combat/zones.py only_from_inside)
        typed["target_inside"] = target["inside"]
    if target.get("from_inside"):  # "you and allies inside may ..."
        typed["requires_inside"] = target["from_inside"]
    if target.get("lent"):  # allies have this button too (combat/zones.py lent_actions)
        typed["lent"] = True
    if target.get("requires_mark"):
        typed["target_requires_mark"] = target["requires_mark"]  # one mark, or a list of which any will do
        if target.get("mark_count"):
            typed["target_mark_count"] = int(target["mark_count"])


def _modifier_area_duration(modifier: dict[str, Any], typed: dict[str, Any]) -> None:
    """Explicit reviewed area dimensions and duration, including Realm-sized Veils; ``dc_plus`` (its save DC), ``attack_plus`` and ``one_a_turn``
    (the word whose use this turn every ability it changes shares)."""
    if modifier.get("dc_plus"):
        typed["numbers"] = {**typed["numbers"], "save_dc": int(typed["numbers"]["save_dc"]) + modifier["dc_plus"]}
    if modifier.get("attack_plus"):
        typed["numbers"] = {**typed["numbers"], "attack_bonus": int(typed["numbers"]["attack_bonus"]) + modifier["attack_plus"]}
    if modifier.get("one_a_turn"):
        typed["one_a_turn"] = modifier["one_a_turn"]
    if modifier.get("counter_disadvantage"):  # a counter against it is rolled with Disadvantage
        typed["numbers"] = {**typed["numbers"], "counter_disadvantage": True}
    if modifier.get("area_size_ft"):
        area = {"shape": modifier.get("area_shape") or "sphere", "size_ft": int(modifier["area_size_ft"])}
        if modifier.get("area_size_ft_by_cl"):
            area["size_ft_by_cl"] = copy.deepcopy(modifier["area_size_ft_by_cl"])
            area["size_ft"] = _area_size_for_cl(area, (typed.get("numbers") or {}).get("cl"))
        if modifier.get("area_width_ft"):
            area["width_ft"] = int(modifier["area_width_ft"])
        if modifier.get("through_walls"):  # it cuts through what stands in the way
            area["spreads"] = True
        if modifier.get("area_stays") and typed.get("area"):  # another size, in the same place
            area = {**{key: value for key, value in typed["area"].items() if key != "size_ft_by_cl"}, **area}
        typed["area"] = area
    elif modifier.get("area_width_ft"):
        typed["area"] = {**typed["area"], "width_ft": modifier["area_width_ft"]}
    if modifier.get("area_place"):
        typed["area"] = {**typed["area"], **modifier["area_place"]}
    if modifier.get("inward_line"):
        typed["inward_line"] = modifier["inward_line"]
    if modifier.get("duration"):
        typed["duration"] = {**(typed.get("duration") or {}), **modifier["duration"]}  # what it states changes, the rest stays


def _reach_fields(modifier: dict[str, Any], typed: dict[str, Any], range_ft: Any, cl: Any) -> Any:
    """The parts of a modifier that decide who its variant can be aimed at (typing pass 2026-09-28, Life-Seal Reach:
    "target a creature bearing your Pulse Seal within 30 feet instead of touching it; 60 feet at Core Formation, 120 at
    Nascent Soul"). ``range_ft_by_cl`` rows ``[low_cl, high_cl, feet]`` REPLACE the ability's reach rather than adding to
    it (``add_range_ft``); ``target_requires_mark`` names a mark its user placed that the target must bear
    (_action_definition turns it into the engine's ``target_requires_condition``). Returns the variant's range. Only a
    modifier that becomes its own variant reaches this code: keep a ``precondition`` (or a cost) in the modifier's data, or
    ``_free_and_harmless`` makes it always-on and its non-optional path applies ``add_range_ft`` alone."""
    for low, high, feet in modifier.get("range_ft_by_cl") or []:
        if int(low) <= int(cl or 1) <= int(high):
            range_ft = typed["range_ft"] = int(feet)
    if modifier.get("target_requires_mark"):
        typed["target_requires_mark"] = str(modifier["target_requires_mark"])
    if modifier.get("target_requires_state"):
        typed["target_requires_state"] = modifier["target_requires_state"]
    if modifier.get("user_requires_state"):  # "while wielding a shield"
        typed["user_requires_state"] = modifier["user_requires_state"]
    typed.update({flag: True for flag in ("ignores_half_cover", "ignores_cover", "through_solid") if modifier.get(flag)})
    return range_ft


MAX_COMBINATIONS = 160  # per ability, the smallest first; only the chosen one is offered in a fight


def _augment_traits(key: str, modifier: dict[str, Any]) -> dict[str, bool]:
    """Whether a modifier is an augment (typed with an Augment tag, typed in the Augment group, or priced as a
    Bible augment bullet: "(+2 CP)" in its bullet title), and what it does to the duration ("removes
    Concentration"; "becomes permanent")."""
    rules = _rules_text()
    text = rules.get(key) or rules.get(str(key).split("#")[0]) or ""
    tags = _typed_tags(TYPED_AUTHORITY).get(key) or _talent_tags(key)
    if not (any(tag.lower().endswith("augment") for tag in tags)
            or re.search(r"\([^()]*?\+\d+\s*CP\b|\+\d+\s*CP\*\*", text)
            or str(modifier.get("group") or "").lower() == "augment"):
        return {}
    duration = modifier.get("duration")
    if isinstance(duration, dict):
        # A FULL augment with a typed duration states its traits there (Eternal
        # Darkness: kind scene, no concentration) instead of in printed words.
        return {"augment": True, "no_concentration": duration.get("concentration") is False,
                "permanent": str(duration.get("kind") or "") == "scene"}
    return {"augment": True, "no_concentration": bool(re.search(r"without Concentration|remov\w* Concentration", text, re.I)),
            "permanent": bool(re.search(r"\bpermanent\b", text, re.I))}


def _augmented_duration(duration: dict[str, Any], traits: dict[str, bool]) -> dict[str, Any]:
    if traits.get("permanent"):
        return {"kind": "scene", "amount": None, "concentration": False}  # the whole fight
    if traits.get("no_concentration"):
        return {**duration, "concentration": False}
    return dict(duration)


def _augments_exclude(one: dict[str, Any], other: dict[str, Any], cl: int = 0) -> bool:
    """Two augments that never share a use: two options of one menu (its record's "together": N, "together_from_cl" lets N of them),
    one whose record excludes the other (Eternal Darkness is stationary, so it cannot carry Clinging Darkness), or two that
    share one once-a-turn word (``one_a_turn``: "apply one Modulation talent")."""
    once = one["modifier"].get("one_a_turn")
    return (bool(once) and once == other["modifier"].get("one_a_turn") and one["key"] != other["key"]
            or one["key"] == other["key"] and _together(one["modifier"], cl) < 2 or other["key"] in (one["modifier"].get("excludes") or ())
            or one["key"] in (other["modifier"].get("excludes") or ()))


def _go_together(parts: list[dict[str, Any]], cl: int = 0, joined: bool = False) -> bool:
    """Whether these augments can share one use: none excludes another, but for one pair that its owner may join while in a
    state (``paired_while``: "apply two Blast Types to every blast"), or on a technique that joins two Aspects
    (``paired_joined``: two different Modulations on one Forged Technique)."""
    clashes = [(one, other) for number, one in enumerate(parts) for other in parts[number + 1:] if _augments_exclude(one, other, cl)]
    return not clashes or len(clashes) == 1 and clashes[0][0]["key"] != clashes[0][1]["key"] and bool(
        clashes[0][0]["modifier"].get("paired_while") or joined and clashes[0][0]["modifier"].get("paired_joined"))


def _serves(part: dict[str, Any], other: dict[str, Any]) -> bool:
    """Whether ``other`` is what this augment adds to: a modifier, or one option of its menu (``needs``; without it, nothing is needed)."""
    needs = part["modifier"].get("needs")
    return not needs or other["key"] in needs or other["choice"] in needs


def _together(modifier: dict[str, Any], cl: int) -> int:
    return int(modifier["together"]) if modifier.get("together") and cl >= modifier.get("together_from_cl", 1) else 1


def _augment_combinations(base: dict[str, Any], primary: str) -> None:
    """Any number of augments on one use, each paid for: every combination of an
    ability's augments is compiled once, and a fight offers only the one its user has chosen (combat/zones.py
    augments; Gate4ControllerEngine.legal_candidates)."""
    singles = [variant for variant in base["variants"] if (variant.get("_compose") or {}).get("traits")]
    if not singles:
        return
    # What changes the damage dice, or multiplies the area, also changes the dice and the area another augment gives.
    singles.sort(key=lambda variant: bool({"damage_type", "damage_die_steps", "area_times"} & set(variant["_compose"]["modifier"])))
    needing = [variant for variant in singles if variant["_compose"]["modifier"].get("needs")]  # "+2 CP on Deepen": never alone
    base["variants"] = [variant for variant in base["variants"] if variant not in needing]
    combos = {variant["_compose"]["choice"]: variant["action_id"] for variant in singles if variant not in needing}
    pool_ids = set(RESOURCE_IDS.values()) - {RESOURCE_IDS["martial_focus"]}
    legal = [[number] for number in range(len(singles))]
    cl = int((base["typed"].get("numbers") or {}).get("cl") or 0)
    joined = bool(base["mechanic"].get("joins_aspects"))

    def full(parts: list[dict[str, Any]], other: dict[str, Any]) -> bool:
        menu = sum(part["key"] == other["key"] for part in parts)
        return bool(menu) and menu >= _together(other["modifier"], cl) or not _go_together([*parts, other], cl, joined)

    for picks in legal:  # grows while it is read: every legal set, one more augment at a time
        parts = [singles[number]["_compose"] for number in picks]
        if len(combos) >= MAX_COMBINATIONS:
            break
        legal += [[*picks, number] for number in range(picks[-1] + 1, len(singles))
                  if not full(parts, singles[number]["_compose"])]
        if len(picks) > 1 and all(any(_serves(part, other) for other in parts) for part in parts):
            effects = base["typed"]["effects"]  # _attach and _changed each take their own copy
            costs = list(base["costs"])
            typed = dict(base["typed"])
            duration = dict(typed.get("duration") or base["mechanic"].get("duration") or {})
            range_ft = base["range_ft"]
            target_kind = base["target_kind"]
            choices = []
            for number, part in zip(picks, parts):
                before_costs = list(costs)
                modifier = part["modifier"]
                if part["added"]:
                    effects = _attach(effects, part["added"], part["when"],
                                      zone_saves=(modifier.get("scope") or "named") == "named",
                                      at_mark=part.get("at_mark"))
                effects = _changed(effects, modifier)
                if modifier.get("extra_cp"):
                    pool = next((resource for resource, _ in costs if resource in pool_ids), RESOURCE_IDS[primary])
                    costs = [(resource, max(amount + modifier["extra_cp"], min(amount, 1)) if resource == pool else amount)
                             for resource, amount in costs]
                    if not any(resource == pool for resource, _ in costs):
                        costs.append((pool, int(modifier["extra_cp"])))
                if modifier.get("martial_focus") and not any(resource == RESOURCE_IDS["martial_focus"] for resource, _ in costs):
                    costs.append((RESOURCE_IDS["martial_focus"], 1))
                costs.extend(part["spend"])
                if modifier.get("cost"):  # its own printed price, as the single augment pays it
                    costs.extend(cost_delta(singles[number]["costs"], [*base["costs"], *part["spend"]]))
                choices.append(choice("modifier:" + part["key"], part["key"], part["name"],
                                      cost_delta(costs, before_costs)))
                if modifier.get("add_range_ft") and range_ft:
                    range_ft = int(range_ft) + int(modifier["add_range_ft"])
                    _state_range(typed, range_ft)
                range_ft = _reach_fields(modifier, typed, range_ft, (base["typed"].get("numbers") or {}).get("cl"))
                if modifier.get("object_recipient"):
                    typed["object_recipient"] = True
                target_kind = modifier.get("target_kind") or target_kind
                _modifier_area_duration(modifier, typed)
                _grow_area(typed, modifier)
                duration = _augmented_duration({**(duration or {}), **(modifier.get("duration") or {})}, part["traits"])
            keys = [part["choice"] for part in parts]
            names = [part["name"] for part in parts]
            typed = {**typed, "effects": effects, "duration": duration, "augments": [part["key"] for part in parts],
                     "variant_of": base["action_id"], "modifier": {"id": "+".join(keys), "name": " + ".join(names), "precondition": ""}}
            action_id = f"{base['action_id']}+aug.{hashlib.sha256('|'.join(sorted(keys)).encode('utf-8')).hexdigest()[:10]}"
            identity = variant(base["action_id"], base["name"], choices)
            base["variants"].append({**base, "action_id": action_id, "name": variant_name(identity), "costs": costs,
                                     "variant": identity,
                                     "typed": typed, "range_ft": range_ft, "target_kind": target_kind, "variants": []})
            combos["|".join(sorted(keys))] = action_id
    def excluded(part: dict[str, Any]) -> list[str]:
        return [other["_compose"]["choice"] for other in singles if other["_compose"] is not part and _augments_exclude(part, other["_compose"], cl)]

    base["loadout"] = {"combos": combos, "augments": [{"key": variant["_compose"]["choice"], "name": variant["_compose"]["name"],
                                                       "costs": [list(cost) for cost in variant["costs"] if cost not in base["costs"]],
                                                       **({"excludes": excluded(variant["_compose"])} if excluded(variant["_compose"]) else {}),
                                                       **({"needs": [other["_compose"]["choice"] for other in singles
                                                                     if _serves(variant["_compose"], other["_compose"])]} if variant in needing else {}),
                                                       **({"paired_while": variant["_compose"]["modifier"]["paired_while"]}
                                                          if variant["_compose"]["modifier"].get("paired_while") else {}),
                                                       **({"paired_joined": True} if joined and variant["_compose"]["modifier"].get("paired_joined") else {}),
                                                       **({"exclude_reason": variant["_compose"]["modifier"]["exclude_reason"]}
                                                          if variant["_compose"]["modifier"].get("exclude_reason") else {})}
                                                      for variant in singles]}


def _action_definition(row: dict[str, Any], actor_id: str, numbers: dict[str, Any]) -> ActionDefinition:
    mechanic = row["mechanic"]
    if mechanic.get("free_half_range") and not row["costs"]:
        if row["range_ft"]:
            row["typed"]["range_ft"] = row["range_ft"] = row["range_ft"] // 2
        effects = row["typed"]["effects"] = copy.deepcopy(row["typed"]["effects"])
        for part in _walk(effects):
            for branch in ("on_hit", "on_fail", "effects"):
                if part.get(branch):
                    part[branch] = [r for r in part[branch] if r.get("source_modifier") not in mechanic["free_without"]]
    area = row["typed"].get("area") or mechanic.get("area") or {}
    if area.get("size_ft_by_cl"):
        # CL-scaled radius_ft only (Domain Pressure): NOT written back into typed["area"], which resolve_typed reads
        # to decide *how* to pick targets (a geometric area needing an aimed destination vs. the target(s) chosen when
        # the candidate was built). A record with no base "size_ft" of its own compiled -- and is meant to keep
        # compiling -- as a direct target pick; giving it a size_ft here would silently switch it to area-aim targeting.
        area = {**area, "size_ft": _area_size_for_cl(area, numbers.get("cl"))}
    # A variant's own typed duration decides its Concentration. An augment may end the need for it
    # (Persistent Darkness) or make it last (Eternal Darkness); an optional modifier that states its
    # own printed duration (Water Breathing: 1 hour without Concentration; Narrow Quarantine: until
    # the end of your next turn, no longer Concentration) already drives typed execution and the zone
    # spec from typed["duration"] (_modifier_area_duration), so the compiled flag must agree instead
    # of falling back to the base mechanic's Concentration. Base abilities keep the mechanic's duration.
    duration = row["typed"].get("duration") if row["typed"].get("augments") or row["typed"].get("variant_of") else mechanic.get("duration")
    typed = {key: value for key, value in row["typed"].items() if key not in {"loadout", "target_mark_count", "target_requires_state", "user_requires_state"}}
    # Final delivery (including forged forms and augments) shares recipient
    # metadata with execution and area-risk previews; no ability-specific cases.
    from .area_recipients import scoped_area
    if typed.get("area"):
        typed["area"] = scoped_area(typed["area"], typed.get("effects"))
    parameters = {"typed": typed, "expected_damage": _expected_damage(typed["effects"], numbers, weapon=typed.get("weapon"), source=row["action_id"])}
    for spend in _walk(typed["effects"]):
        if spend.get("type") == "spend_pool_scaled" and (per := spend.get("per_unit")) and not ("maximum" in spend or spend.get("maximum_formula")):
            parameters["per_unit"] = [spend["resource_id"], per.get("count", 1) * (per["sides"] + 1)]
    if (row["typed"].get("replacement") or {}).get("reliable"):
        # What the guaranteed rider is worth choosing for, kept out of ``expected_damage`` so the AI's
        # enemy-HP finishing test still sees this ability's damage alone (review LUNA74r2 finding 2).
        parameters["rider_utility"] = RELIABLE_RIDER_VALUE
    if (mechanic.get("activation") or {}).get("economy") == "ritual":
        parameters["before_fight"] = True
    if mechanic.get("replaces_attack"):
        parameters["replaces_attack"] = int(mechanic["replaces_attack"])  # so many attacks of the Attack action (action_variants)
        if mechanic.get("use_limit") == "once_per_turn":  # the attacks left over may not go to it again
            parameters.update(once_a_turn=True, blocked_by_turn_flag=f"typed_once_turn:{row['action_id']}")
    if isinstance(row["typed"].get("one_a_turn"), str):
        parameters.update(once_a_turn=True, blocked_by_turn_flag=f"typed_once_turn:{row['typed']['one_a_turn']}")
    if row["economy"] == "no_action":
        # Pressed on its user's turn, costing no Action, once a turn.
        parameters["free_primary"] = True
        if not mechanic.get("any_times"):  # "up to four of these": its own pool is the limit
            parameters["once_a_turn"] = True
            parameters.setdefault("blocked_by_turn_flag", f"typed_once_turn:{row['action_id']}")
    if row.get("loadout"):
        parameters["augment_loadout"] = row["loadout"]  # the ability's augments and the action for each combination
    if row["typed"].get("augments"):
        parameters["augment_of"] = row["typed"]["variant_of"]
    if isinstance(row["typed"].get("target_requires_mark"), str):
        from .typed_executor import mark_condition_id  # only creatures bearing the user's own mark can be aimed at

        parameters["target_requires_condition"] = mark_condition_id(row["typed"]["target_requires_mark"], actor_id)
    if row["typed"].get("target_mark_count"):
        parameters["target_mark_count"] = row["typed"]["target_mark_count"]
    named = mechanic.get("target")
    if isinstance(named, dict) and named.get("unwilling_save"):
        typed["unwilling_save"] = named["unwilling_save"]
    if row["typed"].get("target_requires_state"):
        parameters["target_requires_state"] = row["typed"]["target_requires_state"]
    if row["typed"].get("user_requires_state"):
        parameters["needs"] = row["typed"]["user_requires_state"]
    if isinstance(named, dict) and named.get("requires_state"):
        parameters["target_requires_state"] = named["requires_state"]  # one of event_filters' states ("ringed 3 go stone")
    if isinstance(named, dict) and named.get("larger_by"):  # "a creature at least two sizes larger"
        parameters["target_larger_by"] = named["larger_by"]
    if isinstance(named, dict) and named.get("requires_condition"):
        from .typed_executor import CONDITION_PREFIX  # a reviewed "Target: One creature Grappled by you" (Wrestling throws, Pin)

        wanted = named["requires_condition"]  # a list: any one of them will do
        wanted = [CONDITION_PREFIX + name for name in wanted] if isinstance(wanted, list) else CONDITION_PREFIX + str(wanted)
        marked = parameters.get("target_requires_condition")  # "One Charmed or marked creature": either one will do
        parameters["target_requires_condition"] = [marked, *([wanted] if isinstance(wanted, str) else wanted)] if marked else wanted
        if named["requires_condition"] == "grappled":
            parameters["needs_hold"] = named.get("hold") or "any"  # by this character, and since when (hold_position.hold_on)
    return ActionDefinition(
        source_definition_id=row["action_id"], display_name=row["name"], owner_id=actor_id,
        variant=row.get("variant"),
        economy={"action": EconomyKind.ACTION, "bonus_action": EconomyKind.BONUS_ACTION}.get(row["economy"], EconomyKind.NONE),
        resolution_kind="TYPED", target_kind=row["target_kind"], range_ft=row["range_ft"],
        radius_ft=area.get("size_ft"), costs=tuple(row["costs"]),
        concentration=bool((duration or {}).get("concentration")),
        parameters=parameters,
    )


def register_bundle(engine_templates: dict[str, ActorTemplate], engine_actions: dict[str, ActionDefinition], bundle: dict[str, Any]) -> str:
    """Add a compiled character to an engine's templates and action catalog before the match is created."""
    template = ActorTemplate.model_validate(bundle["actor_template"])
    for row in bundle["action_catalog"]:
        action = ActionDefinition.model_validate(row)
        if action.source_definition_id in engine_actions:
            raise ValueError(f"TYPED_ACTION_ID_COLLISION:{action.source_definition_id}")
        engine_actions[action.source_definition_id] = action
    engine_templates[template.entity_id] = template
    return template.entity_id


def aspect_profile(action, info):
    """Seal zero-cost Aspect cultivation provenance for activation consumers.

    Shared consumers are Mercurial conversion/assimilation and Balanced Flow's
    Qi-powered roll benefits. Explicit source exclusions (prepared items, ordinary
    weapons) win. No Aspect or no Qi chassis leaves the action unchanged.
    """
    typed = (action.parameters or {}).get('typed') or {}
    if not typed.get('aspect') or typed.get('attack_action') or type(typed.get('qi_powered')) is bool:
        return None
    owner_sheet = info.get('owner_sheet') or {}
    if not owner_sheet.get('ability_scores_and_statistics'):
        return None
    _resource_id, _maximum, name = primary_resource(owner_sheet)
    if name.lower() != 'qi':
        return None
    return action.model_copy(update={'parameters': {**action.parameters, 'typed': {**typed, 'qi_powered': True}}})


@lru_cache(maxsize=1)
def rules():
    return json.loads((Path(__file__).resolve().parent / "rules/attack_abilities.json").read_text())


def grants():
    return rules()["grants"]


def option_scopes(options, info):
    """Legal ordinary abilities and recorded-choice scopes, without selecting one.

    Used by select and Drunken Style; owning grants and weapon properties follow
    exactly the same precedence as ordinary compiler attack selection.
    """
    from character_creation.feature_choices import picked

    allowed = list(options)
    if info["kind"] == "weapon":
        from factory_authoring.starting_kits import _authorities

        weapon = _authorities()[1].get(info["source"], {})
        properties = str(weapon.get("properties") or "").lower()
        weapon_class = str(weapon.get("proficiency_class") or "").lower()
        # A thrown melee weapon retains its melee options. Finesse also applies
        # to ranged weapons; its row therefore precedes the class defaults.
        # A catalog weapon usable in melee and at range retains its melee ability.
        for row in rules()["weapon_options"]:
            if (row.get("property") and row["property"] in properties
                    or row.get("class") and row["class"] in weapon_class):
                allowed = list(row["abilities"])
                break
    scopes = [(info["source"], allowed)]
    for grant in grants():
        if grant["owner"] in info["owned_ids"] and grant["attack_kind"] == info["kind"]:
            if grant.get("scope"):
                allowed.extend(a for a in grant["abilities"] if a not in allowed)
                scopes.append((grant["scope"], grant["abilities"]))
            elif in_group({"weapon": {"implement_id": info["source"]}}, grant.get("weapon_group") or picked(info["owner_sheet"], grant["owner"])):
                keys = path_keys.recorded_keys(info["owner_sheet"])
                allowed.extend(grant.get("abilities") or [key for path, key in keys.items() if grant["key_of"] in ("own", path)])
    return allowed, scopes


def select(options, info):
    allowed, scopes = option_scopes(options, info)
    choices = info["owner_sheet"].get("combat_ability_choices") or {}
    for scope, legal in scopes:
        choice = str(choices.get(scope) or "").upper()
        if choice in legal:
            return choice
    return max(allowed, key=lambda ability: info["mods"].get(ability, 0))


def aspect_numbers(action, info):
    typed = action.parameters.get("typed") or {}
    source = str(typed.get("source") or "")
    modifier = str((typed.get("modifier") or {}).get("id") or "")
    for grant in grants():
        if grant["owner"] not in info["owned_ids"] or not grant.get("scope"):
            continue
        # Typed source namespaces identify the Aspect; the training grant supplies
        # its ability for its talents and Unarmed Strike control options.
        prefix = tuple(grant["source_prefix"]) if isinstance(grant["source_prefix"], list) else grant["source_prefix"]
        aspect_action = source.startswith(prefix) or modifier.startswith(prefix)
        if grant["attack_kind"] == "technique":  # "you may use Wisdom as your key ability": only when it is the better one
            better = max(info["mods"].get(ability, 0) for ability in grant["abilities"]) - int((typed.get("numbers") or {}).get("key_mod") or 0)
            if not aspect_action or typed.get("weapon") or better <= 0:
                continue
            numbers = {**typed["numbers"], **{name: int(typed["numbers"].get(name) or 0) + better for name in ("save_dc", "key_mod", "attack_bonus")}}
            return action.model_copy(update={"parameters": {**action.parameters, "typed": {**typed, "numbers": numbers}}})
        natural = ".natural." in action.source_definition_id and not typed.get("modifier")
        if not (aspect_action or typed.get("unarmed_option") or natural):
            continue
        ability = select(grant["abilities"], {**info, "source": grant["scope"], "kind": grant["attack_kind"]})
        bonus = info["mods"].get(ability, 0)
        changed = copy.deepcopy(typed)
        changed["numbers"] = {**changed["numbers"], "save_dc": 8 + info["pb"] + bonus, "key_mod": bonus}
        if aspect_action and not changed.get("weapon"):
            changed["numbers"]["attack_bonus"] = info["pb"] + bonus
        return action.model_copy(update={"parameters": {**action.parameters, "typed": changed}})
    return None


def strike_payload(numbers, pb, mods, count, on_hit):
    """Shared damaging Unarmed Strike packet for ordinary attacks and Athletics' bonus strike.

    Keep ability damage, proficiency and compiled unarmed hit riders together.
    Callers choose their own economy and attack count; this grants no action.
    """
    strength = mods.get("STR", 0)
    return {"effects": [{"type": "attack", "attack_kind": "unarmed", "count": count,
                         "on_hit": [{"type": "damage", "weapon_damage": True}, *copy.deepcopy(on_hit)]}],
            "numbers": {**numbers, "attack_bonus": pb + strength}, "weapon": unarmed_strike_weapon(strength),
            "duration": {"kind": "instant"}, "range_ft": None, "source": "unarmed_strike"}


def compile_basic_actions(info: dict[str, Any]) -> list[ActionDefinition]:
    """Add the missing Damage option without changing creatures with a better basic strike."""
    profile = info["attack_profiles"]["unarmed"]
    return _basic_unarmed_strike(info["actions"], info["short"], info["actor_id"], info["numbers"],
                                info["pb"], info["mods"], info["attack_count"], profile["on_hit"],
                                profile["expected_extra_damage"], unarmed_strike_weapon)


def plain_unarmed_attack(action: ActionDefinition, actor_id: str) -> bool:
    """An unarmed attack the fighter can always make with the Attack action: its own, free, unconditional and damaging --
    a natural weapon's or the Way of the Iron Fist's strike. A paid or special technique delivered as an unarmed strike (Empty
    Palm Scripture, Batter), a modifier's variant or a reaction does not take the basic Unarmed Strike's place."""
    typed = (action.parameters or {}).get("typed") or {}
    if (action.owner_id != actor_id or action.economy != EconomyKind.ACTION or action.costs or "#" in action.source_definition_id
            or not typed.get("attack_action") or not typed.get("weapon") or typed.get("modifier") or typed.get("variant_of")
            or any("requires_" in str(key) or str(key).startswith("blocked_by_")
                   for mapping in (action.parameters or {}, typed) for key in mapping)):
        return False
    return any(isinstance(effect, dict) and effect.get("type") == "attack" and effect.get("attack_kind") == "unarmed"
               and any(isinstance(hit, dict) and hit.get("type") == "damage" and hit.get("weapon_damage") for hit in effect.get("on_hit") or [])
               for effect in typed.get("effects") or [])


def _basic_unarmed_strike(actions: list[ActionDefinition], short: str, actor_id: str, numbers: dict[str, int], pb: int,
                          mods: dict[str, int], attacks: int, extra_hits: list[dict[str, Any]], extra_average: int, weapon_payload: Any) -> list[ActionDefinition]:
    """Hunt 53: the 2024 Unarmed Strike's Damage option, which every creature has -- an attack (proficient, Strength) that
    deals 1 + Strength modifier Bludgeoning damage, one per attack of the Attack action, with the on-hit passives that ride
    unarmed strikes. Its Grapple and Shove options are ``_unarmed_options``. Not added when a plain unarmed attack
    (``plain_unarmed_attack``: a natural weapon, Iron Fist) already deals at least as much: that attack is how the fighter
    strikes unarmed. Named ``.natural.`` so the talents that change "your Unarmed Strike" (``_core_modifier_pass``) and the
    special unarmed attacks (``_bind_unarmed_strikes``) use it like a natural weapon's attack."""
    strength = mods.get("STR", 0)
    expected = attacks * max(0, 1 + strength) + extra_average
    if any(plain_unarmed_attack(row, actor_id) and int(row.parameters.get("expected_damage") or 0) >= expected for row in actions):
        return []
    typed = {**strike_payload(numbers, pb, mods, attacks, extra_hits), "attack_action": True}
    return [ActionDefinition(source_definition_id=f"action:typed.{short}.natural.unarmed_strike", display_name="Unarmed Strike",
                             owner_id=actor_id, economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                             range_ft=5, parameters={"typed": typed, "expected_damage": expected})]


def name_damage_effects(effects, label):
    """Copy a source's effects and fill missing extra/deferred damage names."""
    def walk(value):
        if isinstance(value, list):
            return [walk(row) for row in value]
        if isinstance(value, dict):
            row = {key: walk(child) for key, child in value.items()}
            if row.get("type") == "extra_damage" or (row.get("type") == "damage" and row.get("deferred")):
                row.setdefault("damage_label", label)
            return row
        return value

    return walk(effects)


def label_riders(action, info):
    typed = action.parameters.get("typed") or {}
    # Only the outer action is known here. Source-owned rows were named before
    # attachment; never infer their owner from the last modifier on the action.
    replacement = name_damage_effects(typed, action.display_name)
    if replacement != typed:
        return action.model_copy(update={"parameters": {**action.parameters, "typed": replacement}})
    return None


RULES = Path(__file__).resolve().parent / "rules" / "weapon_specials.json"


# Hundred-Hand Battle Mandala's Weapon Forms: the printed construction rules ("edged cutting weapon as Blade; mace, hammer, club, or striking axe as Hafted; spear, staff,
# glaive, or halberd as Polearm; chain, whip, rope dart, or flexible segmented weapon as Flexible") applied to the catalog.
FORMS = {
    **dict.fromkeys(("bi_shou", "dao", "duan_dao", "duan_jian", "emei_ci", "gou_shuang_gou", "hu_die_dao", "jian", "lian", "liu_ye_dao",
                     "xi_jian", "zhan_ma_dao", "zi_wu"), "Blade"),
    **dict.fromkeys(("bang", "chui", "da_chui", "gan_bang", "gu_duo", "lang_ya_bang", "shou_chui", "tie_bian", "tie_chi", "tie_jian",
                     "zhan_chui", "zhan_gao", "fu", "shou_fu", "yue", "zhan_fu"), "Hafted"),
    **dict.fromkeys(("biao_qiang", "cha_hu_cha", "chang_qiang", "duan_cha", "duan_qiang", "gang_cha", "ge", "guandao_yanyuedao", "gun", "ji",
                     "mao", "mei_jian_dao", "qiang", "yue_ya_chan"), "Polearm"),
    **dict.fromkeys(("jie_bian", "liu_xing_chui", "ruan_bian", "san_jie_gun", "sheng_biao", "lian_jia_bang"), "Flexible"),
    **dict.fromkeys(("fei_biao", "tong_zhu"), "Thrown"),
}
BLADE_AXES = ("fu", "shou_fu", "yue", "zhan_fu")  # Kensei: "A Blade is a dagger, sword, saber, cutting-edged axe"


@lru_cache(maxsize=1)
def _groups() -> dict[str, list[str]]:
    return ((json.loads(RULES.read_text(encoding="utf-8")).get("proficiency") or {}).get("groups") or {})


def aspect_weapons() -> dict[str, str]:
    """The weapon group each weapon Aspect fights with (the Spear's "Approved Spear Weapons", the Saber's "Qualifying Sabers")."""
    return _weapon_rules().get("mastery_aspects") or {}


def with_aspect_weapon(typed: dict[str, Any], aspect: str | None) -> bool:
    """Whether this attack is made with a weapon of this Aspect."""
    return aspect in aspect_weapons() and in_group(typed, aspect_weapons()[aspect])


def weapon_item(typed: dict[str, Any] | None) -> str:
    """The short name of the weapon an attack is made with: its own, or the one that delivers an Aspect's strike."""
    return str(((typed or {}).get("weapon") or {}).get("implement_id") or (typed or {}).get("source") or "").rsplit(".", 1)[-1]


def in_group(typed: dict[str, Any], group: str) -> bool:
    """Whether a compiled weapon action's item (``weapon_item``) belongs to a weapon proficiency group. The group
    "one_handed_melee" (Weapon-Wheel Body: "any one-handed melee weapon you are proficient with") is read from the weapon
    itself: a melee attack (no range) whose properties do not say Two-Handed, with the character proficient."""
    if group == "blade":
        item = weapon_item(typed)
        return bool((typed or {}).get("weapon")) and (FORMS.get(item) == "Blade" or item in BLADE_AXES)
    if group == "melee":  # Thousand-Fold Steel Body's Tempered Weapon: "one melee weapon you are proficient with"
        return bool((typed or {}).get("weapon")) and not (typed or {}).get("range_ft") and bool((typed or {}).get("proficient")) \
            and str((typed or {}).get("source") or "") != "improvised_weapon"
    if group == "one_handed_melee":
        weapon = (typed or {}).get("weapon") or {}
        return bool(weapon) and not (typed or {}).get("range_ft") and bool((typed or {}).get("proficient")) \
            and "two-handed" not in str(weapon.get("properties") or "").lower() and str((typed or {}).get("source") or "") != "improvised_weapon"
    members = _groups().get(group) or []
    item = weapon_item(typed)
    return bool((typed or {}).get("weapon")) and (members == "*" or item in members)


def chosen_items(actions: Any, group: str, count: int) -> list[str]:
    """The first ``count`` distinct weapon items of ``group`` among ``actions`` (base weapon attacks, in action-id order)."""
    out: list[str] = []
    for action in sorted(actions, key=lambda a: a.source_definition_id):
        typed = (action.parameters or {}).get("typed") or {}
        if "#" in action.source_definition_id or typed.get("delivered_by") or not in_group(typed, group) \
                or not any(isinstance(e, dict) and e.get("type") == "attack" for e in typed.get("effects") or []):
            continue
        item = str(typed.get("source") or "").rsplit(".", 1)[-1]
        if item not in out:
            out.append(item)
        if len(out) >= count:
            break
    return out


def body_key(info: dict[str, Any]) -> str:
    """The character's Body Refining key ability code (path_keys.feature_key on the compiled sheet)."""
    return path_keys.feature_key(info.get("owner_sheet") or {}, path_keys.BODY_REFINING)


def body_key_name(info: dict[str, Any]) -> str:
    """The display name of the character's Body Refining key ability, for variant labels."""
    return path_keys.ABILITY_NAMES[body_key(info)]


def constitution_typed(info: dict[str, Any], typed: dict[str, Any]) -> dict[str, Any]:
    """A copy of a weapon attack's typed spec using the Cultivation Attack Modifier and the Body Refining key ability modifier for damage."""
    variant = copy.deepcopy(typed)
    variant["numbers"]["attack_bonus"] = info["numbers"]["attack_bonus"]
    variant["weapon"]["damage"]["modifier"] = int((info.get("mods") or {}).get(body_key(info), 0) or 0) + int(typed.get("magic_bonus") or 0)
    return variant


def _integrated_rows(info: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for mid in info["owned_ids"] for row in (info["mechanics"].get(mid) or {}).get("effects") or []
            if isinstance(row, dict) and row.get("type") == "path_passive" and row.get("kind") == "integrated_weapon"]


def integrated_bases(info: dict[str, Any]) -> list[Any]:
    """The base weapon attack actions that get a "(Constitution)" variant (their group integrated; a "choose" group only its
    chosen weapons). reach_bonus.py calls it so an integrated weapon's reach variant exists in its Constitution form too."""
    rows = _integrated_rows(info)
    groups = sorted({str(row.get("group")) for row in rows})
    if not groups:
        return []
    # A group whose every row says "choose" is limited to the chosen weapons (a row without it keeps the whole group).
    limits = {g: max(int(row.get("choose") or 0) for row in rows if str(row.get("group")) == g) for g in groups
              if all(row.get("choose") for row in rows if str(row.get("group")) == g)}
    allowed = {g: set(chosen_items([a for a in info["actions"] if a.economy == EconomyKind.ACTION], g, n)) for g, n in limits.items()}
    out = []
    for base in info["actions"]:
        typed = (base.parameters or {}).get("typed") or {}
        item = str(typed.get("source") or "").rsplit(".", 1)[-1]
        if base.economy != EconomyKind.ACTION or "#" in base.source_definition_id or typed.get("delivered_by") or not any(
                in_group(typed, g) and (g not in allowed or item in allowed[g]) for g in groups):
            continue
        if any(isinstance(e, dict) and e.get("type") == "attack" for e in typed.get("effects") or []):
            out.append(base)
    return out


def _flat_extra(row: dict[str, Any]) -> bool:
    """Whether a modifier's extra damage is one plain, unconditional first-hit number."""
    if row.get("type") != "extra_damage" or not row.get("source_modifier"):
        return False
    if row.get("applies_to") not in (None, "target") or row.get("first_hit_only") is not True:
        return False
    if row.get("deferred") or row.get("weapon_damage") or row.get("damage_types") or row.get("inherit_damage_type"):
        return False
    if str(row.get("formula") or "none").strip().lower() not in ("", "none"):
        return False
    return isinstance(row.get("flat"), int) and not isinstance(row.get("flat"), bool) and int(row["flat"]) != 0


def _label(row: dict[str, Any], typed: dict[str, Any]) -> str:
    """A player-facing source: the row's own label, else the action's modifier name, else the raw source id."""
    named = row.get("damage_label") or row.get("label")
    if named:
        return str(named)
    source = str(row.get("source_modifier") or "Modifier")
    modifier = typed.get("modifier") or {}
    return str(modifier.get("name") or source) if modifier.get("id") == source else source


def _fold(action: Any) -> None:
    parameters = getattr(action, "parameters", None) or {}
    typed = parameters.get("typed")
    if not isinstance(typed, dict):
        return
    effects = typed.get("effects") or []
    if not isinstance(effects, list):
        return
    attacks = [row for row in effects if isinstance(row, dict) and row.get("type") == "attack"]
    if len(attacks) != 1:
        return  # a sequence's rows belong to different attacks; do not guess which one a modifier means
    attack = attacks[0]

    kept: list[Any] = []
    moved: list[dict[str, Any]] = []
    roll_sources: list[str] = []
    for row in effects:
        if row is attack or not isinstance(row, dict):
            kept.append(row)
            continue
        source = str(row.get("source_modifier") or "")
        if (row.get("type") == "attack_modifier" and source
                and row.get("applies_to") in (None, "self")
                and str(row.get("duration") or "instant") == "instant"
                and str(row.get("condition") or "none") in ("", "none")
                and not int(row.get("distance_ft") or 0)
                and isinstance(row.get("flat"), int) and not isinstance(row.get("flat"), bool)
                and int(row["flat"]) != 0):
            attack["first_roll_bonus"] = int(attack.get("first_roll_bonus") or 0) + int(row["flat"])
            roll_sources.append(_label(row, typed))
            continue
        if _flat_extra(row):
            moved.append({**row, "first_hit_only": True})
            continue
        kept.append(row)
    if moved:
        attack["on_hit"] = [*(attack.get("on_hit") or []), *moved]
    typed["effects"] = kept

    on_hit = attack.get("on_hit") or []
    kept_hits: list[Any] = []
    bonus = 0
    damage_sources = list(attack.get("first_hit_damage_source") or [])
    for row in on_hit:
        if isinstance(row, dict) and _flat_extra(row):
            bonus += int(row["flat"])
            damage_sources.append(_label(row, typed))
        else:
            kept_hits.append(row)
    if bonus:
        attack["first_hit_damage"] = int(attack.get("first_hit_damage") or 0) + bonus
        attack["first_hit_damage_source"] = list(dict.fromkeys(damage_sources))
        attack["on_hit"] = kept_hits
    if roll_sources:
        attack["first_roll_source"] = list(dict.fromkeys([*(attack.get("first_roll_source") or []), *roll_sources]))
    elif attack.get("first_roll_bonus") and not attack.get("first_roll_source"):
        # A maneuver provider may already have composed the roll delta (docket_maneuvers.py) without naming it.
        attack["first_roll_source"] = [_label({"source_modifier": (typed.get("modifier") or {}).get("id")}, typed)]


def fold_pre_roll_attack_modifiers(info: dict[str, Any]) -> None:
    """Fold every composed action's pre-roll modifier rows; last, so appended variants are included."""
    for action in info.get("actions") or []:
        _fold(action)
    return None


def capture(action, info):
    """Record a source's literal printed descriptors on its action."""
    from .rule_help import printed_rule_text
    typed = (action.parameters or {}).get('typed') or {}
    source = typed.get('source')
    if not source or source not in info['mechanics']:
        return None
    text = printed_rule_text(source)
    heading = text.split('\n', 1)[0]
    match = re.match(r'#+\s*.+?\s+-\s+(.+)$', heading)
    if not match:
        return None
    tags = [tag.strip().lower() for tag in match[1].split(',') if tag.strip()]
    return action.model_copy(update={'parameters': {**action.parameters, 'typed': {
        **typed, 'source_categories': tags,
        'source_decoded_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()}}})


def delivery_range_ft(action: Any) -> int | None:
    """Printed delivery distance for docket maneuvers and generic weapon binding.

    Melee weapons use explicit reach when present, otherwise the legacy compiled
    range field (Reach weapons already encode 10 ft there). Ranged/thrown attacks
    keep their range. No default 5 ft may replace a known weapon distance.
    """
    from .attack_reach import melee
    if melee(action) and action.reach_ft is not None:
        return action.reach_ft
    return action.range_ft if action.range_ft is not None else action.reach_ft


def _kind(row: Any, typed: dict[str, Any], attack: dict[str, Any]) -> str:
    if ".natural." in row.source_definition_id:
        return "natural"
    if str(attack.get("attack_kind") or "") == "unarmed" or typed.get("unarmed_option"):
        return "unarmed"
    if row.source_definition_id.endswith("#thrown"):
        return "thrown"
    return "ranged" if int(typed.get("range_ft") or 0) > 5 else "melee"


def weapon_attacks(actions: list[Any], actor_id: str) -> list[tuple[Any, dict[str, Any], dict[str, Any], str]]:
    """Return owned base hostile ACTION attacks as (action, typed, attack, kind)."""
    out = []
    for row in actions:
        typed = (row.parameters or {}).get("typed") or {}
        economy = getattr(row.economy, "value", row.economy)
        attack = next((e for e in typed.get("effects") or [] if isinstance(e, dict) and e.get("type") == "attack"), None)
        base_id = row.source_definition_id.split("#")[0]
        if (row.owner_id != actor_id or economy != "ACTION" or row.target_kind != "HOSTILE_ENTITY" or attack is None or typed.get("variant_of")
                or ("#" in row.source_definition_id and not row.source_definition_id.endswith("#thrown"))
                or str(typed.get("source") or "").startswith("improvised") or not (typed.get("weapon") or typed.get("unarmed_option"))
                or row.parameters.get("requires_held_weapon") or base_id.endswith((".wall_attack",))):
            continue
        out.append((row, typed, attack, _kind(row, typed, attack)))
    return out


# ---- Folded from combat/ext/target_limits.py (FOLDEXT4) ----
# Per-target use limits ("once per creature/target per rest/scene", owner
# 2026-09-29: a per-creature limit is one use per creature per fight). This
# module's compiler pass widens the use counter (per_target_counters, called
# where the compiler finishes its resources); the fight then keeps the real
# limit as a condition:typed.target_uses ledger on the user ---
# combat/action_legality.py refuses a second use on a creature already listed
# (not_twice_on_one_creature) and combat/typed_executor.py records each use
# once its effects resolve (spent_on_these_creatures, via note_use). Code is
# moved as-is except relative imports and the private ``_label`` helper, which
# is renamed ``_target_uses_label`` because this module already has an ``_label``.

NAME = "target_uses"
PER_TARGET_USES = 99  # what a per-target counter starts at: enough that the count itself never stops a use
USES = "resource:uses."

# The printed limit, as ``_fight_limited`` above reads it (lower case, "text:" and underscores
# removed).  The creature may be named before the rest ("once per creature per long rest") or after it ("once per
# long rest per creature"): the two are the same printed limit, so both word orders are read here.  A limit that
# names no creature at all ("once per long rest", "once per item per scene") is not a per-creature limit and is
# left to the compiler's fight-wide counter.
_PER_CREATURE = r"(?:target|creature)"
_PER_WHEN = r"(?:scene|combat|fight|encounter|day|week|short rest|long rest)"
PER_TARGET = re.compile(rf"\b(?:once|pb times) per (?:{_PER_CREATURE} per { _PER_WHEN }|{ _PER_WHEN } per { _PER_CREATURE })\b")

# Which rest the printed limit recharges on, for the reason the player is shown.  Anything a fight is shorter than
# (a scene, a day, a week) is reported as coming back after the fight, which is what it does.
RECHARGE = {"short rest": "a Short Rest", "long rest": "a Long Rest"}


def recharge_label(limit: str) -> str:
    """How long the printed limit lasts, in the words a player reads: "a Short Rest", "a Long Rest" or
    "the end of this fight"."""
    text = str(limit or "").lower().replace("_", " ")
    for printed, plain in RECHARGE.items():
        if printed in text:
            return plain
    return "the end of this fight"


_LIMIT_LINE = re.compile(r"^\s*(?:use )?limit\s*:\s*(.+)$|\*\*(?:use )?limit:\*\*\s*([^\n|]+)", re.I | re.M)


def printed_limit(mechanic_id: str) -> str:
    """The use limit behind an ability's recharge reason, in the player's words.

    A FULL record quotes its typed ``use_limit`` (the same field the compiler
    carries on its actions); every other record keeps the printed "Use Limit:"
    line from authority/typed_mechanics/rules_text.json.
    """
    limit = _typed_limits(TYPED_AUTHORITY).get(mechanic_id)
    if limit:
        text = str(limit).removeprefix("text:").replace("_", " ").strip().rstrip(".")
        return text[:1].upper() + text[1:] if text else text
    found = _LIMIT_LINE.search(_rules_text().get(mechanic_id) or "")
    return (found.group(1) or found.group(2)).strip() if found else ""


def recharge_for(counter: str) -> str:
    """When the printed limit behind ``counter`` comes back, in the words a player reads."""
    return recharge_label(printed_limit(mechanic_key(counter)))


def condition_id() -> str:
    from .typed_executor import CONDITION_PREFIX

    return CONDITION_PREFIX + NAME


def per_target_limit(mechanic: dict[str, Any]) -> bool:
    limit = str(mechanic.get("use_limit") or "").lower().removeprefix("text:").replace("_", " ")
    return bool(PER_TARGET.search(limit))


def mechanic_key(resource_id: str) -> str:
    """The ability a use counter belongs to: "resource:uses.<key>" (a modifier's) or "resource:uses.action:typed.<short>.<key>"."""
    rest = resource_id.removeprefix(USES)
    return rest.split(".", 2)[2] if rest.startswith("action:typed.") and rest.count(".") >= 2 else rest


def per_target_counters(resources: list[Any], mechanics: dict[str, Any]) -> list[Any]:
    """The compiled resources with each per-target limit's use counter widened (the compiler calls this last)."""
    out = []
    for row in resources:
        if row.resource_id.startswith(USES) and per_target_limit(mechanics.get(mechanic_key(row.resource_id)) or {}):
            row = ResourceDefinition(resource_id=row.resource_id, initial=PER_TARGET_USES, maximum=PER_TARGET_USES)
        out.append(row)
    return out


def is_per_target(actor: Any, resource_id: str) -> bool:
    return resource_id.startswith(USES) and int(actor.resource_maximums.get(resource_id) or 0) == PER_TARGET_USES


def _ledger(actor: Any) -> tuple[str | None, dict[str, list[str]]]:
    for iid, condition in actor.conditions.items():
        if condition.condition_id == condition_id():
            return iid, {key: list(value) for key, value in ((condition.data or {}).get("used") or {}).items()}
    return None, {}


def used_on(actor: Any, counter: str, subject: Any, limit: str) -> bool:
    """Whether the ability has been used on this creature as often as its limit allows: once, or PB times."""
    often = actor.proficiency_bonus if limit.lower().removeprefix("text:").startswith("pb times") else 1
    return _ledger(actor)[1].get(counter, []).count(getattr(subject, "entity_id", subject)) >= often


def _target_uses_label(engine: Any, used: dict[str, list[str]], names: dict[str, str]) -> str:
    """The plain sentence the player's sheet shows for a recorded use.

    Each recorded use is described in its own sentence, naming the creature, the ability **and that ability's own**
    recharge: two abilities with different printed limits (Kindle the Wounded Breath's Short Rest, Soul Sunder's
    Long Rest) must not be explained by one shared rest, so the recharge is read per counter.  ``mechanic_key``
    (an ability id) is deliberately *not* the fallback for the ability's name: a missing display name is left out
    rather than shown as an id.
    """
    parts = []
    for counter, ids in used.items():
        who = ", ".join(engine.state.actors[i].display_name if i in engine.state.actors else i for i in dict.fromkeys(ids))
        ability = names.get(counter)
        said = f"Already used on {who}"
        if ability:
            said += f" with {ability}"
        parts.append(f"{said}; comes back after {recharge_for(counter)}.")
    return " ".join(parts)


def note_use(engine: Any, actor: Any, counter: str, subject: Any, source: str, name: str | None = None) -> None:
    """Put ``subject`` on the list of creatures ``counter`` has been used on (state changes only through the engine's evented calls)."""
    subject_id = getattr(subject, "entity_id", subject)
    iid, used = _ledger(actor)
    used[counter] = [*used.get(counter, []), subject_id]
    names = {**(next((c.data or {} for c in actor.conditions.values() if c.condition_id == condition_id()), {}).get("names") or {}),
             **({counter: name} if name else {})}
    if iid is not None:
        del actor.conditions[iid]
        engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                             payload={"condition_id": condition_id(), "instance_id": iid})
    engine._apply_condition(actor, condition_id(), source, actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"used": used, "names": names, "label": _target_uses_label(engine, used, names)})


def _counters(actor: Any, action: Any) -> list[str]:
    return [resource for resource, _amount in getattr(action, "costs", ()) or () if is_per_target(actor, resource)]


def not_twice_on_one_creature(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    counters = _counters(actor, action)
    if not counters or not getattr(candidate, "target_ids", None):
        return None
    for counter in counters:
        limit = (action.parameters["typed"].get("use_limit") or "") if counter.startswith(USES + "action:typed.") else printed_limit(mechanic_key(counter))
        if any(used_on(actor, counter, target_id, limit) for target_id in candidate.target_ids):
            return False
    return True


def _subjects(ctx: Any) -> list[Any]:
    """The creatures this use was actually made on, for the ledger.

    You are one of them whenever the use was aimed at you, because a printed "once per creature" is spent on you
    just as it is spent on anyone else:

    * an **ally-or-self** ability whose candidate you chose yourself -- combat/typed_executor.py keeps an
      explicitly selected self recipient on those, so you are a real target here (Kindle the Wounded Breath);
    * a **self-only** ability, where you are the only creature it can ever be used on.

    An **area** is different: it names no single creature, and standing inside your own cone or Aspect is not
    choosing yourself, so the user is not recorded against it (unchanged behaviour).
    """
    chosen = list(ctx.targets or ([ctx.target] if ctx.target is not None else []))
    area = ((getattr(ctx, "typed", None) or {}).get("area") or {})
    if area.get("size_ft"):
        return [subject for subject in chosen if subject is not ctx.actor]
    if ctx.actor in chosen or str(getattr(ctx.action, "target_kind", "")) == "SELF":
        return chosen or [ctx.actor]
    return chosen


def spent_on_these_creatures(ctx: Any) -> None:
    counters = _counters(ctx.actor, ctx.action)
    for counter in counters:
        for subject in _subjects(ctx):
            if subject is not None:
                note_use(ctx.engine, ctx.actor, counter, subject, ctx.source, ctx.action.display_name)
