"""Wondrous equipment shared by the compiler and table loadout."""

import copy
from collections import Counter

from .ability_scores import base_scores, effective_score


def given_item_key(index, item):
    """Retain an item's inventory key when earlier belongings are left behind."""
    return (item or {}).get("_equipment_key") or f"given.{index}"


def kit_armour(kit, owner_items):
    """The treasure armour of the starting kit with its key; a given armour worn in its place goes by its own key."""
    worn = kit.get("resolved_treasure_armor")
    named = [row for _, row in wondrous_equipment(kit, owner_items)]
    return [("treasure_armor", worn)] if worn and all(row is not worn for row in [*named, *((item or {}).get("record") for item in owner_items or ())]) else []


def wondrous_equipment(kit, owner_items):
    """Stable inventory keys and carried treasure records, from either acquisition path."""
    purchases = kit.get("resolved_treasure_purchases") or {}
    for index, row in enumerate(purchases.get("wondrous") or []):
        if isinstance(row, dict) and not row.get("_left"):
            yield f"wondrous.{index}", row
    for index, item in enumerate(owner_items or []):
        if (item or {}).get("kind") == "wondrous":
            yield given_item_key(index, item), item["record"]


def named_arms(kit, owner_items, attuned):
    """(the weapons among the wondrous treasures, the kit with their armour or Shield on): one that is not attuned is its plain base item."""
    weapons = []
    for key, row in wondrous_equipment(kit, owner_items):
        if (row.get("chassis") or {}).get("damage"):
            plain = {} if key in attuned else {"refinement_bonus": 0, "treasure_id": None}
            weapons.append({**row, "inventory_key": key, **plain})
        elif row.get("chassis") and key in attuned:
            kit = {**kit, "resolved_treasure_armor": row}
    return weapons, kit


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







def _part_ids(row, column):
    """The ids of the enchantments or enhancements (``column``) and of the material on one treasure weapon, armour or Shield."""
    material = row.get("material") or {}
    return [one[column] for one in row.get(f"{column.split('_')[0]}s") or []] + ([material["material_id"]] if material else [])


def _named(value, key, word="$item"):
    """An item part's rules with "$item" naming the item that carries it."""
    if isinstance(value, str):
        return value.replace(word, key)
    if isinstance(value, list):
        return [_named(one, key, word) for one in value]
    if isinstance(value, dict):
        return {_named(name, key, word): _named(one, key, word) for name, one in value.items()}
    return value


def _gate(row, field, state):
    held = row.get(field)
    row[field] = [*([held] if isinstance(held, str) else held or []), state]


def item_parts(weapons, kit, owner_items):
    """(part id, item key) for every enchantment, enhancement and material on the fighter's weapons, armour and Shields."""
    for row in (entry["row"] for entry in weapons):
        if row["treasure"]:
            for part in _part_ids(row, "enchantment_id"):
                yield part, row["inventory_key"]
    armours = [*kit_armour(kit, owner_items), *((given_item_key(index, item), item["record"]) for index, item in enumerate(owner_items or [])
                                                if item.get("kind") == "armour")]
    for key, row in armours:
        for part in _part_ids(row, "enhancement_id"):
            yield part, key


def _own_strike(where, key):
    """Whether an event reading is of a strike with the item itself ("with" names its key)."""
    return any(str(word).split("+")[0] == key for word in (where or {}).get("with") or [])


def bound(parts, mechanics, features):
    """(the ids, the ability table with them): each part's record as its item's own. It holds only while the item is borne
    (combat/event_filters.py "borne"): its buttons and Reactions, what answers an event and its feature blocks are all gated."""
    table, ids, seen = dict(mechanics), [], Counter()
    from .factory_compiler import _every_row

    parts = list(parts)
    for part, key in parts:
        if part not in mechanics:
            continue
        seen[part] += 1
        own = part if seen[part] == 1 else f"{part}@{seen[part]}"
        block = features.get(part)
        record = _named(copy.deepcopy({**mechanics[part], "blocks": [block, *(block.get("also") or [])] if block else []}), key)
        if table[part].get("weapon_hits"):
            record["weapon_hits"] = _named(table[part]["weapon_hits"], key)
        state = f"borne {key} {part}"
        setup = next((e for e in record["effects"] if e.get("event") == "initiative"), {})
        if setup.get("channel_types"):
            kinds = sorted({kind.upper() for other, item in parts if key == item and other != part
                            for row in _every_row(mechanics[other]) for kind in row.get("damage_types", [])})
            setup["effects"][0]["rule"].update(channel_types=kinds, part=part)
        if record.get("charges"):
            record["tags"] = [*record.get("tags", ()), key]
        if seen[part] > 1:
            record["name"] = f"{record['name']} ({seen[part]})"
        record["activation"] = dict(record["activation"])
        answered = (record["activation"].get("trigger_reading") or {}).get("where")
        if more := setup.get("improve_hits"):
            choices = setup["effects"][0]["options"]
            def offer(label, change=None):
                name = f"expression_{len(choices)}_{part.rsplit('.', 1)[-1]}"
                choices.append({"label": label, "effects": [{"type": "state", "name": name, "label": label, "applies_to": "self", "duration": "until_removed"}]})
                if change:
                    record.setdefault("upgrades", []).append({"of": [other], "while": name, "set": change})
                return name

            for other, item in parts:
                if item != key or other == part:
                    continue
                base = table[other] = copy.deepcopy(table[other])
                label = base["name"]
                if (base.get("range") or {}).get("feet"):
                    offer(label + ": Range", {"range": {**base["range"], "feet": base["range"]["feet"] + more["range"]}})
                if more.get("die") and any(c["resource"] == "cp" for way in base.get("cost") or [] for c in way):
                    offer(label + ": Cost", {"cost": [[{**c, "amount": c["amount"] - 1} if c["resource"] == "cp" else c for c in way] for way in base["cost"]]})
                for kind, title in (("forced_movement", "Movement"), ("save", "First save")):
                    effects = copy.deepcopy(base["effects"])
                    rows = [e for e in _every_row(effects) if e.get("type") == kind]
                    if not rows or kind == "save" and not more.get("die"):
                        continue
                    for effect in rows:
                        if kind == "save":
                            effect["first_disadvantage"] = other
                        else:
                            effect["distance_ft"] += more["movement"]
                    offer(label + ": " + title, {"effects": effects})
                for hit in list(_every_row(base.get("weapon_hits"))):
                    if hit.get("type") != "damage" or not hit.get("dice"):
                        continue
                    name = offer(label + ": Damage")
                    dice = hit["dice"]
                    raised = {**dice, "sides": min(10, dice["sides"] + more["step"])} if more.get("step") else dice
                    extra = [{**hit, "dice": {"count": 1, "sides": more["die"]}}] if more.get("die") else []
                    old = dict(hit)
                    hit.clear()
                    hit.update(type="if_state", names=[name], applies_to="self", effects=[{**old, "dice": raised}, *extra], otherwise=[old])
        _gate(record["activation"], "needs", state + " struck" if _own_strike(answered, key) else state)
        for answer in record.get("answers") or []:
            _gate(answer["activation"], "needs", state)
        for option in record.get("options") or []:
            _gate(option, "needs", state)
        for effect in record["effects"]:
            if effect["type"] == "on_event":
                _gate(effect, "self", state + " struck" if _own_strike(effect, key) else state)
        for spec in record["blocks"]:
            spec.pop("also", None)
            if spec["block"] == "defense":
                for entry in spec["defenses"]:
                    _gate(entry, "requires_self", state)
            elif spec["block"] == "aura":
                _gate(spec, "while", state)
            else:
                for row in spec.get("rules") or spec.get("passive_traits") or [spec]:
                    answers = row.get("on") if isinstance(row.get("on"), list) else []
                    _gate(row, "self", state + " struck" if answers and all(_own_strike(one.get("where"), key) for one in answers) else state)
        table[own] = record
        ids.append(own)
    return ids, table


def weapon_hits(row, mechanics):
    """What a weapon's enchantments and material add to its own hits: their records' ``weapon_hits``."""
    def stamped(effect, part):  # its own rows too ("if the target ..."), so each knows which part it comes from
        return {**effect, **{name: [stamped(one, part) for one in effect[name]] for name in ("effects", "otherwise") if effect.get(name)},
                "item_property": part}

    return [stamped(_named(effect, row["inventory_key"]), part)
            for part in ([*_part_ids(row, "enchantment_id"), row.get("treasure_id")] if row.get("treasure") else ())
            for effect in (mechanics.get(part) or {}).get("weapon_hits") or []]


def item_profile(row, mechanics):
    """How the material and enchantments of a weapon or armour change the item itself (their records' ``item_profile``): "ranged_add_ft"
    on a bow's or crossbow's normal range, "thrown_times" both ranges of a thrown weapon, "weight_times" its weight, and
    "protected" (it cannot be disarmed or dropped against its bearer's will), "returns" a thrown weapon to hand;
    "reach_ft" is a melee weapon's own reach, "strikes" the state its target must be in ("not within 20"); "strength" and "stealth" stand in for the armour's own requirement and Disadvantage."""
    return {name: value for column in ("enchantment_id", "enhancement_id") for part in [*_part_ids(row, column), row.get("treasure_id")]
            for name, value in ((mechanics.get(part) or {}).get("item_profile") or {}).items()}


def borne(engine, actor, key, part, struck=None):
    """Whether this fighter has the item where its part works: a weapon or Shield in hand, armour on; and the part not suppressed.
    ``struck``: what answers the item's own hit or kill -- the strike proves where it was (a thrown weapon has left the hand)."""
    from . import armour, carry, item_uses

    item = carry.item_of(carry.carrying_of(engine, actor.entity_id), key=key)
    if item is None or item_uses.suppressed(engine, actor.entity_id, key, part):
        return False
    if struck or any(held.condition_id == carry.STORED and held.data["item_key"] == key and held.data.get("lends_origin") for held in actor.conditions.values()):
        return True
    if item.get("shield"):
        return armour.shield_item_key(engine, actor) == key and armour.shield_in_hand(engine, actor)
    bearer, location = carry.item_location(engine, actor, item)
    weapon = item.get("weapon_action")
    if bearer != actor.entity_id or not weapon:
        return bearer == actor.entity_id and (location == "worn" or not item.get("body_slot") and item["kind"] != "armor")
    return not carry.supports_grips(engine, actor) or weapon in carry.weapon_grips(engine, actor)


def owned_treasures(kit, owner_items, attuning):
    """The treasures whose own rules hold for this fighter, and how many uses each has: a wondrous treasure it carries (worn, if it
    has a body slot; attuned or available for live attunement), and every batch of consumables. Also returns the wondrous item bindings."""
    uses, parts = {}, []
    for key, row in wondrous_equipment(kit, owner_items):
        if (not row.get("body_slot") or key in attuning["worn"]) and (not row.get("attunement_slots") or key in attuning["attuned"] or attuning["live"]):
            parts.append((row.get("treasure_id"), key))
            uses.setdefault(row.get("treasure_id"), None)
    batches = [*((kit.get("resolved_treasure_purchases") or {}).get("consumables") or []),
               *(item["record"] for item in owner_items or [] if item.get("kind") == "consumable")]
    for row in batches:
        if "lifetime" in row and "action" not in row["lifetime"]:
            continue
        uses[row.get("consumable_id")] = (uses.get(row.get("consumable_id")) or 0) + int(row.get("batch_quantity") or 1)
    return uses, parts


def per_charged_item(ids, mechanics, uses):
    """(ids, the ability table) with a record's "per_item" {"options", "effects"} written out once for each charged treasure
    carried: "$item" names its pool of charges and "$name" the treasure. With none carried the ability is not there."""
    charged = [(key.rsplit(".", 1)[-1], mechanics[key]["name"]) for key, quantity in uses.items()
               if not quantity and (mechanics.get(key) or {}).get("charges")]
    table, kept = dict(mechanics), []
    for key in ids:
        record = mechanics.get(key) or {}
        if "per_item" in record:
            if not charged:
                continue
            written = {part: [_named(_named(copy.deepcopy(row), item), name, "$name") for item, name in charged for row in rows]
                       for part, rows in record["per_item"].items()}
            table[key] = {**record, **{part: [*(record.get(part) or []), *rows] for part, rows in written.items()}}
        kept.append(key)
    return kept, table


def stocked(uses, mechanics, pb):
    """(the ability table with every consumable's use costing one piece of it, the pools of pieces and of printed charges). A record's
    ``charges`` is the treasure's number of charges ("pb": as many as its bearer's Proficiency Bonus); its costs, its options' and its parts', name them "charge"."""
    from .gate2_runtime_models import ResourceDefinition

    table, pools = dict(mechanics), []
    for key, quantity in uses.items():
        record = mechanics.get(key) or {}
        for block in record.get("blocks") or ():
            if block.get("block") == "generate":  # charges the item itself stores, empty when the fight starts
                resource = "resource:named." + block["resource"]
                pools.append({"name": block["resource"].replace("_", " ").title(), "resource_id": resource,
                              "definition": ResourceDefinition(resource_id=resource, initial=0, maximum=block["max"])})
        most = quantity or (pb if record.get("charges") == "pb" else record.get("charges"))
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
