"""Starting kits: printed Background kit plus the highest Path's kit, as catalog items.

The kits live in the generated ``Tianxia_Starting_Kit_Authority_R1.json`` (built
by ``tools/build_starting_kit_authority.py`` from the printed Background sentences
and the Mortal equipment catalog).  Every choice is a closed menu of concrete
options; weapon choices require an explicit pick compatible with the build.
Printed entries with no catalog item stay verbatim as trinkets.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping, NamedTuple, Sequence

from app.core import FoundryError

APP_ROOT = Path(__file__).resolve().parents[1]
KIT_AUTHORITY_PATH = "authority/Tianxia_Starting_Kit_Authority_R1.json"
CATALOG_PATH = "authority/Tianxia_Mundane_Equipment_Catalog_R1.json"
CATALOG_SHA256 = "ba64bf85f2ba37e2208952a11d61a71ac1b12a9b2f1d6808d50f50619a0ec039"
PATH_OPTIONS = ("option_a", "option_b")
_UNIT_CC = {"CC": 1, "ST": 10, "GT": 100}


def _invalid(message: str, **details: Any) -> FoundryError:
    return FoundryError("STARTING_KIT_INVALID", message, details=details or None)


def _authority_bytes(relative: str) -> bytes:
    path = APP_ROOT / relative
    if path.is_symlink() or not path.is_file():
        raise _invalid("A starting-kit authority file is missing.", path=relative)
    return path.read_bytes()


class _KitAuthorities(NamedTuple):
    kits: dict[str, Any]
    catalog: dict[str, dict[str, Any]]
    kit_sha256: str


@lru_cache(maxsize=1)
def _authorities() -> _KitAuthorities:
    kit_data = _authority_bytes(KIT_AUTHORITY_PATH)
    kits = json.loads(kit_data)
    catalog_data = _authority_bytes(CATALOG_PATH)
    if hashlib.sha256(catalog_data).hexdigest() != CATALOG_SHA256:
        raise _invalid("A starting-kit authority file does not match its pin.", path=CATALOG_PATH)
    catalog = json.loads(catalog_data)
    if kits.get("sources", {}).get("catalog", {}).get("sha256") != CATALOG_SHA256:
        raise _invalid("The starting-kit authority is bound to a different catalog.")
    return _KitAuthorities(kits, {item["item_id"]: item for item in catalog["items"]}, hashlib.sha256(kit_data).hexdigest())


def item_definition(item_id: str) -> dict[str, Any]:
    """Return a copy of a pinned catalog item for shared combat weapon queries.

    Used by weapon_delivery (weapon families) and Gravity (weapon proficiency).
    Unknown items return an empty dictionary; callers cannot alter the catalog.
    """
    import copy
    return copy.deepcopy(_authorities().catalog.get(str(item_id), {}))


def seeded_roll(seed: str, label: str, sides: int) -> int:
    """A server-owned die roll: reproducible from the seed, not chosen by the model."""

    if not isinstance(seed, str) or not seed:
        raise _invalid("A seeded roll needs a non-empty server seed.", label=label)
    digest = hashlib.sha256(f"tianxia.starting_kit.v1|{seed}|{label}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % sides + 1


def wealth_multiplier(background_id: str, seed: str) -> dict[str, Any]:
    """Background wealth tier x seeded 1d20 fortune roll, applied to the CL treasure budget."""

    kits = _authorities().kits
    tier = background_kit(background_id)["wealth_tier"]
    roll = seeded_roll(seed, f"fortune:{background_id}", 20)
    fortune = [row for row in kits["wealth"]["fortune_roll"] if row["min_roll"] <= roll][-1]
    tier_multiplier = kits["wealth"]["tiers"][tier]
    return {
        "wealth_tier": tier,
        "tier_multiplier": tier_multiplier,
        "fortune_roll": roll,
        "fortune": fortune["label"],
        "fortune_multiplier": fortune["multiplier"],
        "multiplier": round(tier_multiplier * fortune["multiplier"], 4),
    }


def wealth_tier_multipliers() -> dict[str, float]:
    kits = _authorities().kits
    return dict(kits["wealth"]["tiers"])


def path_kit_item_ids(path_id: str) -> set[str]:
    """Every item the Path's printed kit (Option A) names, including each closed-choice option."""
    kits = _authorities().kits
    entries = list(kits["path_kits"].get(path_id, {}).get("option_a", {}).get("entries", []))
    result: set[str] = set()
    while entries:
        entry = entries.pop()
        if entry.get("item_id"):
            result.add(entry["item_id"])
        entries.extend(entry.get("options") or [])
    return result


def background_kit(background_id: str) -> dict[str, Any]:
    kits = _authorities().kits
    kit = kits["background_kits"].get(background_id)
    if kit is None:
        raise _invalid("The Background has no printed starting kit.", background_id=background_id)
    return deepcopy(kit)


def printed_background_items(background_id: str) -> list[str]:
    """The printed kit entries, verbatim and in printed order."""

    return [entry["printed"] for entry in background_kit(background_id)["entries"]]


def _path_entries(path_id: str, path_option: str) -> tuple[list[dict[str, Any]], int]:
    kits = _authorities().kits
    kit = kits["path_kits"].get(path_id)
    if kit is None:
        raise _invalid("The Path has no starting kit.", path_id=path_id)
    if path_option not in PATH_OPTIONS:
        raise _invalid("The Path kit option must be option_a or option_b.", path_option=path_option)
    return deepcopy(kit[path_option]["entries"]), int(kit[path_option]["coin_cc"])


def _options(entry: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Expand a choice into concrete options (category menus become one option per item)."""

    kits = _authorities().kits
    options: list[dict[str, Any]] = []
    for option in entry["options"]:
        if option["kind"] == "category":
            options.extend({"kind": "item", "item_id": item_id, "quantity": 1} for item_id in kits["category_menus"][option["menu"]])
        else:
            options.append(deepcopy(option))
    return options


def _label(option: Mapping[str, Any], catalog: Mapping[str, Mapping[str, Any]]) -> str:
    if option["kind"] == "trinket":
        return option["text"]
    if option["kind"] == "coin":
        dice = option["roll"]
        return f"Starting coin: {dice['count']}d{dice['sides']} × {_UNIT_CC[option['unit']]} Copper Coins"
    if option["kind"] == "bundle":
        return " + ".join(_label(part, catalog) for part in option["items"])
    quantity = option.get("quantity", 1)
    name = catalog[option["item_id"]]["name"]
    return f"{quantity} × {name}" if quantity != 1 else name


def path_kit_summary(path_id: str, path_option: str) -> str:
    """A short description of one Path kit option for the option menu."""

    catalog = _authorities().catalog
    entries, coin_cc = _path_entries(path_id, path_option)
    parts = []
    for entry in entries:
        options = entry["options"] if entry["kind"] == "choice" else [entry]
        parts.append(" or ".join("any listed weapon" if option["kind"] == "category" else _label(option, catalog) for option in options))
    coin = f"{coin_cc // 10} ST" if coin_cc % 10 == 0 else f"{coin_cc} CC"
    return "; ".join([*parts, coin]) if parts else f"{coin} to buy your own gear"


def highest_path(path_ids: list[str], progression_by_cl: Mapping[str, str] | None) -> str:
    """The Path with the most levels; ties go to the first selected Path."""

    counts = {path_id: 0 for path_id in path_ids}
    for path_id in (progression_by_cl or {}).values():
        if path_id in counts:
            counts[path_id] += 1
    return max(path_ids, key=lambda path_id: (counts[path_id], -path_ids.index(path_id)))


def _kit_entries(background_id: str, path_id: str, path_option: str):
    return [("background", background_kit(background_id)["entries"]), ("path", _path_entries(path_id, path_option)[0])]


def _weapon_option(option, catalog):
    return any(catalog[item_id].get("category") == "weapon" for item_id in _option_item_ids(option))


def kit_places(background_id: str, path_id: str, path_option: str = "option_a", category: str = "weapon") -> dict[str, list[tuple[str, int | None]]]:
    """The weapons (or shields) a kit can hold, each with the places it comes from: the choice and the number of the pick, or None where it is always there."""
    catalog, found = _authorities().catalog, {}
    for source, entries in _kit_entries(background_id, path_id, path_option):
        for index, entry in enumerate(entries):
            choice = entry["kind"] == "choice"
            for number, option in enumerate(_options(entry) if choice else [entry]):
                for item_id in _option_item_ids(option):
                    if catalog[item_id].get("category") == category:
                        found.setdefault(item_id, []).append((f"{source}:{index}", number if choice else None))
    return found


def _item_requirements(requirements):
    # Every character can make an unarmed strike without carrying an item.
    return [row for row in requirements if "unarmed" not in row.get("kinds", ())]


def weapon_choice_indices(background_id, path_id, path_option, requirements, *, picks=None, purchases=()):
    """Keep choices that can complete the best attainable printed weapon kit.

    A bit per ability keeps distinct melee/ranged needs separate. Existing picks
    constrain later menus; indices always address the original printed menu.
    No matching on character concepts or aspect/weapon names occurs here.
    """
    from weapon_requirements import item_fits_requirement

    catalog = _authorities().catalog
    requirements = _item_requirements(requirements)
    if not requirements:
        return {}

    def mask(item_ids):
        return sum(1 << index for index, need in enumerate(requirements)
                   if any(item_fits_requirement(catalog.get(item_id, {}), need) for item_id in item_ids))

    fixed = mask(purchases)
    choices = []
    for source, entries in _kit_entries(background_id, path_id, path_option):
        for index, entry in enumerate(entries):
            if entry["kind"] == "choice":
                options = _options(entry)
                choices.append((f"{source}:{index}", options, [mask(_option_item_ids(option)) for option in options]))
            else:
                fixed |= mask(_option_item_ids(entry))
    result = {}
    for choice_id, options, masks in choices:
        if not any(_weapon_option(option, catalog) for option in options):
            continue
        scores = {}
        for index, value in enumerate(masks):
            possible = {fixed | value}
            for other_id, other_options, other_masks in choices:
                if other_id == choice_id:
                    continue
                pick = (picks or {}).get(other_id)
                values = [other_masks[pick]] if type(pick) is int and 0 <= pick < len(other_options) else other_masks
                possible = {current | other for current in possible for other in values}
            scores[index] = max(current.bit_count() for current in possible)
        best = max(scores.values())
        allowed = [index for index in scores if scores[index] == best]
        fitting = [index for index in allowed if masks[index]]
        result[choice_id] = fitting or allowed
    return result


def ammunition_choice_indices(background_id, path_id, path_option, *, picks=None, purchases=()):
    """Constrain printed ammunition choices to the weapons actually selected."""
    from weapon_requirements import ammunition_requirement

    catalog = _authorities().catalog
    selected_ids = set(purchases)
    choices = []
    for source, entries in _kit_entries(background_id, path_id, path_option):
        for index, entry in enumerate(entries):
            if entry["kind"] != "choice":
                selected_ids |= _option_item_ids(entry)
                continue
            options = _options(entry)
            choice_id = f"{source}:{index}"
            choices.append((choice_id, options))
            pick = (picks or {}).get(choice_id)
            if type(pick) is int and 0 <= pick < len(options):
                selected_ids |= _option_item_ids(options[pick])
    needed = {ammo["item_id"] for item_id in selected_ids
              if (ammo := ammunition_requirement(catalog.get(item_id, {})))}
    result = {}
    for choice_id, options in choices:
        if any(_weapon_option(option, catalog) for option in options):
            continue
        offered = set().union(*(_option_item_ids(option) for option in options)) & needed
        if offered:
            fitting = [index for index, option in enumerate(options) if offered <= _option_item_ids(option)]
            if fitting:
                result[choice_id] = fitting
    return result


def choice_menus(background_id: str, path_id: str, path_option: str = "option_a", *,
                 requirements=(), picks=None) -> list[dict[str, Any]]:
    """Closed menus for every choice in the kit, for the local model to pick from."""

    catalog = _authorities().catalog
    menus = []
    allowed = weapon_choice_indices(background_id, path_id, path_option, requirements, picks=picks)
    allowed.update(ammunition_choice_indices(background_id, path_id, path_option, picks=picks))
    for source, entries in _kit_entries(background_id, path_id, path_option):
        for index, entry in enumerate(entries):
            if entry["kind"] == "choice":
                menus.append({
                    "choice_id": f"{source}:{index}",
                    "printed": entry.get("printed"),
                    "options": [_label(option, catalog) for option in _options(entry)],
                    "items": [catalog.get(option.get("item_id")) or {} for option in _options(entry)],
                    "fallback_index": None if any(_weapon_option(option, catalog) for option in _options(entry)) else 0,
                    "allowed_indices": allowed.get(f"{source}:{index}", list(range(len(_options(entry))))),
                })
    return menus


def resolve_starting_kit(
    background_id: str,
    path_id: str,
    *,
    path_option: str = "option_a",
    picks: Mapping[str, int] | None = None,
    seed: str | None = None,
    purchases: Sequence[str] | None = None,
    weapon_requirements: Sequence[Mapping[str, Any]] = (),
    resolution_version: int = 2,
) -> dict[str, Any]:
    """Resolve items, trinkets and coin; new weapon choices never silently default.

    Printed coin without an amount is a seeded roll; ``seed`` is required for such kits.
    ``purchases`` (Option B only) are catalog items bought in order with the
    kit's coin, as a 5.5e character spends starting gold.
    Version 1 is only for re-deriving sealed legacy kits, including their printed
    fallback and original warning-free payload. New construction uses version 2.
    """

    if type(resolution_version) is not int or resolution_version not in (1, 2):
        raise _invalid("The starting-kit resolution version is not supported.", resolution_version=resolution_version)
    catalog = _authorities().catalog
    picks = dict(picks or {})
    path_entries, coin_cc = _path_entries(path_id, path_option)
    items: list[dict[str, Any]] = []
    trinkets: list[dict[str, Any]] = []
    coin_rolls: list[dict[str, Any]] = []
    choices: list[dict[str, Any]] = []
    allowed = weapon_choice_indices(background_id, path_id, path_option, weapon_requirements, picks=picks, purchases=purchases or ()) if resolution_version == 2 else {}
    ammo_choices = ammunition_choice_indices(background_id, path_id, path_option, picks=picks, purchases=purchases or ()) if resolution_version == 2 else {}

    def add(option: Mapping[str, Any], *, source: str, printed: str | None) -> None:
        if option["kind"] == "bundle":
            for part in option["items"]:
                add(part, source=source, printed=printed)
        elif option["kind"] == "trinket":
            trinkets.append({"source": source, "text": option.get("text") or printed, "value_cc": 0})
        elif option["kind"] == "coin":
            dice = option["roll"]
            rolls = [seeded_roll(seed, f"coin:{background_id}:{printed}:{index}", dice["sides"]) for index in range(dice["count"])]
            coin_rolls.append({"printed": printed, "dice": f"{dice['count']}d{dice['sides']}", "rolls": rolls,
                               "unit": option["unit"], "amount_cc": sum(rolls) * _UNIT_CC[option["unit"]]})
        else:
            row = catalog[option["item_id"]]
            quantity = int(option.get("quantity", 1))
            item = {
                "item_id": row["item_id"],
                "name": row["name"],
                "quantity": quantity,
                "source": source,
                "unit_price_cc": row["price_cc"],
                "value_cc": row["price_cc"] * quantity,
            }
            if printed:
                item["printed"] = printed
            if option.get("quantity_printed") is False:
                item["quantity_printed"] = False
            items.append(item)

    for source, entries in (("background", background_kit(background_id)["entries"]), ("path", path_entries)):
        for index, entry in enumerate(entries):
            printed = entry.get("printed")
            if entry["kind"] != "choice":
                add(entry, source=source, printed=printed)
                continue
            options = _options(entry)
            choice_id = f"{source}:{index}"
            pick = picks.get(choice_id)
            fallback = not (isinstance(pick, int) and not isinstance(pick, bool) and 0 <= pick < len(options))
            if resolution_version == 2 and fallback and any(_weapon_option(option, catalog) for option in options):
                raise _invalid("Choose a weapon from the printed starting-kit menu.", choice_id=choice_id, pick=pick)
            selected = 0 if fallback else pick
            if choice_id in ammo_choices and selected not in ammo_choices[choice_id]:
                raise _invalid("Choose the ammunition your weapon uses.", choice_id=choice_id, pick=pick)
            if selected not in allowed.get(choice_id, range(len(options))):
                raise _invalid("Choose starting weapons that your selected abilities can use.", choice_id=choice_id, pick=selected)
            choices.append({"choice_id": choice_id, "selected_index": selected, "fallback_used": fallback,
                            "selected": _label(options[selected], catalog)})
            add(options[selected], source=source, printed=printed)

    coin_total = coin_cc + sum(row["amount_cc"] for row in coin_rolls)
    bought = list(purchases or ())
    if bought and path_option != "option_b":
        raise _invalid("Only the Option B kit (coin) can buy gear.", path_option=path_option)
    for item_id in bought:
        row = catalog.get(item_id)
        if row is None:
            raise _invalid("A purchased item is not in the mundane catalog.", item_id=item_id)
        if row["price_cc"] > coin_total:
            raise _invalid("The kit's coin cannot pay for a purchased item.", item_id=item_id, price_cc=row["price_cc"], coin_cc=coin_total)
        coin_total -= row["price_cc"]
        items.append({
            "item_id": row["item_id"], "name": row["name"], "quantity": 1, "source": "purchase",
            "unit_price_cc": row["price_cc"], "value_cc": row["price_cc"],
        })

    resolved = {
        "schema_version": f"TianxiaFoundry.ResolvedStartingKit.v{resolution_version}",
        "background_id": background_id,
        "path_id": path_id,
        "path_option": path_option,
        "items": items,
        "trinkets": trinkets,
        "coin_cc": coin_total,
        "path_coin_cc": coin_cc,
        "printed_coin_rolls": coin_rolls,
        "choices": choices,
        "total_item_value_cc": sum(item["value_cc"] for item in items),
        "authority_sha256": _authorities().kit_sha256,
        **({"purchases": bought} if bought else {}),
    }
    if resolution_version == 1:
        return resolved

    from weapon_requirements import ammunition_requirement, item_fits_requirement

    warnings = []
    for source, entries in _kit_entries(background_id, path_id, path_option):
        for index, entry in enumerate(entries):
            if entry["kind"] != "choice":
                continue
            options = _options(entry)
            if not any(_weapon_option(option, catalog) for option in options):
                continue
            for need in _item_requirements(weapon_requirements):
                if not any(item_fits_requirement(catalog[item_id], need)
                           for option in options for item_id in _option_item_ids(option)):
                    choice = next(row for row in choices if row["choice_id"] == f"{source}:{index}")
                    warnings.append(f"{source.capitalize()} weapon choice ({choice['selected']}): none of its printed options supplies a weapon for {need['name']}.")
    ammo_ids = set()
    for item in items:
        ammo = ammunition_requirement(catalog[item["item_id"]])
        if ammo is None or ammo["item_id"] in ammo_ids:
            continue
        ammo_ids.add(ammo["item_id"])
        if not any(row["item_id"] == ammo["item_id"] for row in items):
            warnings.append(f"{item['name']} needs {ammo['label']} ammunition, but this printed kit supplies none; no ammunition was added.")
    for need in _item_requirements(weapon_requirements):
        if not any(item_fits_requirement(catalog[item["item_id"]], need) for item in items):
            warnings.append(f"{need['name']}: the selected printed kit cannot supply a usable weapon for this ability.")
    if warnings:
        resolved["warnings"] = warnings
    return resolved


def mundane_goods() -> list[dict[str, Any]]:
    """Everything the printed price lists sell."""
    return list(_authorities().catalog.values())


def _option_item_ids(option: Mapping[str, Any]) -> set[str]:
    if option["kind"] == "bundle":
        return set().union(*(_option_item_ids(part) for part in option["items"])) if option["items"] else set()
    return {option["item_id"]} if option["kind"] == "item" else set()


def kit_choice_item_ids(background_id: str, path_id: str, path_option: str) -> set[str]:
    """Return fixed and selectable mundane gear IDs in one printed kit option."""
    result: set[str] = set()
    for entries in (background_kit(background_id)["entries"], _path_entries(path_id, path_option)[0]):
        for entry in entries:
            if entry["kind"] == "choice":
                for option in _options(entry):
                    result |= _option_item_ids(option)
            elif entry["kind"] in {"item", "bundle"}:
                result |= _option_item_ids(entry)
    return result


def feasible_kit_item_ids(background_id: str, path_id: str, seed: str) -> set[str]:
    """Return gear the owner can select from either printed kit option.

    Character creation uses this when deciding whether named equipment is
    genuinely unavailable.  The set includes closed-choice items from both
    options and any catalog item Option B can buy with its seeded starting coin.
    """
    catalog = _authorities().catalog
    # This is a budget query, not a weapon-selection decision.
    coin_cc = _path_entries(path_id, "option_b")[1]

    def rolled_coin(entry):
        if entry["kind"] == "choice":
            return rolled_coin(_options(entry)[0]) if not any(_weapon_option(option, catalog) for option in _options(entry)) else 0
        if entry["kind"] == "bundle":
            return sum(rolled_coin(part) for part in entry["items"])
        if entry["kind"] != "coin":
            return 0
        dice = entry["roll"]
        return sum(seeded_roll(seed, f"coin:{background_id}:{entry.get('printed')}:{index}", dice["sides"])
                   for index in range(dice["count"])) * _UNIT_CC[entry["unit"]]

    coin_cc += sum(rolled_coin(entry) for entry in background_kit(background_id)["entries"])
    return (
        kit_choice_item_ids(background_id, path_id, "option_a")
        | kit_choice_item_ids(background_id, path_id, "option_b")
        | {item_id for item_id, row in catalog.items() if int(row.get("price_cc") or 0) <= coin_cc}
    )


def deterministic_kit_coin_cc(
    background_id: str, path_id: str, path_option: str, *, picks: Mapping[str, int] | None = None,
) -> int:
    """Guaranteed coin for mandatory gear, shared by planning and validation.

    Count Path coin and fixed or already pinned Background entries only. Dice
    contribute their minimum (one per die); unchosen Background options add
    nothing. This policy never rolls dice or changes actual kit resolution.
    """
    picks = picks or {}

    def coin(entry: Mapping[str, Any]) -> int:
        if entry["kind"] == "bundle":
            return sum(coin(part) for part in entry["items"])
        if entry["kind"] == "coin":
            return int(entry["roll"]["count"]) * _UNIT_CC[entry["unit"]]
        return 0

    total = _path_entries(path_id, path_option)[1]
    for index, entry in enumerate(background_kit(background_id)["entries"]):
        if entry["kind"] == "choice":
            options = _options(entry)
            pick = picks.get(f"background:{index}")
            if type(pick) is int and 0 <= pick < len(options):
                total += coin(options[pick])
        else:
            total += coin(entry)
    return total
