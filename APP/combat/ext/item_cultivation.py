"""Named cultivated item properties, shared by Empty Palm and treasure readers.

Empty Palm discovers inventory refinements, inscriptions/enhancements and live
item-bound effects here. Native weapon, thrown_equipment and treasure_armor readers consult the
same persisted per-item suppression receipt. Physical attacks, shield protection,
possession, original durations and costs are never suppressed by that receipt.
The compiler's item_property tag identifies all effects of ONE inscription.
held_properties/held_property_value/held_property are the shared reader for an item's typed
properties; apply_item_property is the one effect block that records them as condition data.
"""
from ..treasure_equipment import given_item_key

HOLLOWED_ITEM = "condition:typed.hollowed_item"


def seal_properties(bundle, info):
    records = [("treasure_weapon", info["kit"].get("resolved_treasure_weapon")),
               ("treasure_armor", info["kit"].get("resolved_treasure_armor"))]
    records += [(given_item_key(i, r), r.get("record")) for i, r in enumerate(info["owner_items"])]
    found = {}
    for key, record in records:
        if not isinstance(record, dict):
            continue
        props = []
        refinement = int(record.get("refinement_bonus") or 0)
        if refinement:
            benefit = "AC" if (record.get("chassis") or {}).get("armor_category") else "attack and damage rolls"
            props.append({"key": "refinement", "name": f"Refinement (+{refinement} to {benefit})", "bonus": refinement})
        for row in [*(record.get("enchantments") or []), *(record.get("enhancements") or [])]:
            props.append({"key": row.get("enchantment_id") or row.get("enhancement_id") or row["name"], "name": row["name"]})
        if props:
            found[key] = props
    if not found:
        return None
    # Only the matching item rows change: copy them and the containers above them, never the whole bundle.
    carrying = bundle["carrying"]
    items = [{**item, "cultivated_properties": found[item["key"]]} if item["key"] in found else item
             for item in carrying["items"]]
    return {**bundle, "carrying": {**carrying, "items": items}}


def suppressed(engine, owner_id, item_key, property_id):
    """Pure per-physical-item query for Empty Palm, weapons and treasure armor.

    Receipts live on the original inventory owner so transfer cannot reset them.
    Without the applied condition every reader is inert.
    """
    owner = engine.state.actors.get(owner_id)
    return owner is not None and any(
        c.condition_id == HOLLOWED_ITEM
        and (c.data or {}).get("item_key") == item_key
        and (c.data or {}).get("property_id") == property_id
        for c in owner.conditions.values())


def weapon_item(engine, actor, action):
    """Original inventory identity, including a borrowed weapon's attack variants."""
    from ..weapon_delivery import physical_weapon_id

    physical = ((action.parameters or {}).get("requires_held_weapon") or
                physical_weapon_id(action.source_definition_id, action.parameters))
    original = engine.action_catalog.get(physical) or action
    owner = original.owner_id or actor.entity_id
    from ..carry import carrying_of, item_of

    item = item_of(carrying_of(engine, owner), weapon_action=physical)
    return owner, item["key"] if item is not None else None


def item_identities(item):
    """Every name one physical item is known by: inventory key, weapon action, catalogue item id."""
    if isinstance(item, str):
        return {item}
    if not isinstance(item, dict):
        return set()
    return {str(item[field]) for field in ("key", "weapon_action", "item_id", "implement_id") if item.get(field)}


def _names_item(name, item):
    """Whether an item_properties entry names this item ('*' or no name is every item)."""
    if name in (None, "", "*"):
        return True
    if isinstance(name, dict):
        name = name.get("item") or name.get("id")
    return str(name) in item_identities(item)


def _item_held(actor, item):
    """Whether the actor currently has this item in hand or wears it.

    Reuses the engine's own possession records: a dropped/taken row
    (combat/carry) or an explicit equipment_readiness of 0 (stowed) is not held.
    An item with no record keeps the ordinary default, held.
    """
    from ..carry import lost_to_another_hand, owned_item_location

    key = item.get("key") if isinstance(item, dict) else None
    if key:
        if lost_to_another_hand(actor, key):
            return False
        location = owned_item_location(actor, key)
        if location is not None and not location.startswith("hand:"):
            return False
    readiness = actor.equipment_readiness or {}
    return not any(identity in readiness and not readiness[identity] for identity in item_identities(item))


def _item_property_data(actor, item):
    """The item's own data and the actor's active typed conditions that may name it."""
    from ..typed_executor import is_active_typed_condition

    if isinstance(item, dict):
        yield item
        yield item.get("typed") or {}
    for condition in actor.conditions.values():
        if is_active_typed_condition(condition) and not (condition.data or {}).get("dropped_at"):
            yield condition.data or {}


def held_properties(actor, item):
    """Properties the actor's data gives one held or worn item, or {} when absent.

    ``item`` is an inventory row, typed packet or any mapping with the engine's
    own identity fields (key, weapon_action, item_id, implement_id). A data
    holder -- the item itself, its typed packet or an active condition on the
    actor -- carries ``item_properties: [{item, properties: {...}}]``; entries
    naming this item (or "*") merge in order. Nothing is read for an item the
    actor has dropped, given away or stowed (see _item_held).
    """
    if not item or not _item_held(actor, item):
        return {}
    properties = {}
    for data in _item_property_data(actor, item):
        for entry in data.get("item_properties") or ():
            if isinstance(entry, dict) and _names_item(entry.get("item"), item):
                properties.update(entry.get("properties") or {})
    return properties


def held_item(engine, actor, typed, source=None):
    """The engine's held/wielded record for the item an attack packet uses, or None.

    Identity comes from equipment_properties.packet_weapon (the one delivery
    contract) and the catalogue action the packet resolved from; possession from
    weapon_delivery.available_weapons and the inventory through combat/carry. No
    second item store is created.
    """
    from ..carry import carrying_of, item_of
    from ..equipment_properties import packet_weapon
    from ..weapon_delivery import available_weapons, weapon_item

    identity = packet_weapon(engine, actor.entity_id, typed or {}, source)
    if not identity:
        return None
    base = str(identity).split("#", 1)[0]
    if base not in available_weapons(engine, actor, include_busy=True):
        return None
    row = item_of(carrying_of(engine, actor.entity_id), weapon_action=base) or {}
    return {**row, "weapon_action": base, "item_id": row.get("item_id") or weapon_item(engine, base),
            "typed": typed or {}}


def held_property(ctx, key):
    """One raw held-item property for this activation, or None when absent."""
    item = held_item(ctx.engine, ctx.actor, ctx.typed, ctx.action.source_definition_id)
    return held_properties(ctx.actor, item).get(key) if item else None


def held_property_value(ctx, key, *, channel=None):
    """One numeric held-item property for this attack, resolved by the engine's formulas (0 when absent)."""
    from ..typed_amounts import formula_value

    item = held_item(ctx.engine, ctx.actor, ctx.typed, ctx.action.source_definition_id)
    if not item:
        return 0
    properties = held_properties(ctx.actor, item)
    channels = properties.get("magic_channels")
    if channel is not None and channels and channel not in channels:
        return 0
    if properties.get("suppress_magic") and (not channels or channel in channels):
        return 0
    value = properties.get(key)
    if type(value) is int:
        return value
    if not isinstance(value, str):
        return 0
    name = value[1:] if value.startswith("@") else value
    name = {"key": "key_ability_modifier"}.get(name, name)
    return int(formula_value(name, ctx.numbers, unknown=0)[0] or 0)


def apply_item_property(ctx, effect):
    """Store one typed item property as a condition the held-item readers share.

    Data form: item_properties: [{item, properties}] on the activation's actor.
    item names the activation's weapon (or "*" when it names no single item,
    e.g. a hymn on a touched ally weapon), so held_properties can match it
    through the engine's ordinary item identities. Values are the authority's
    own JSON data (no Python objects, no floats); the condition carries the
    activation's expiry and survives table commit/reload like any other
    condition.
    """
    properties = effect.get("properties")
    if not isinstance(properties, dict) or not properties:
        return
    name = _item_property_name(ctx)
    ctx.engine._apply_condition(
        ctx.actor, "condition:typed.item_property", ctx.source, ctx.actor.entity_id,
        expires_on=ctx.expires_on() or "END_OF_HOLDER_NEXT_TURN",
        data={"item_properties": [{"item": name, "properties": dict(properties)}],
              "name": effect.get("name") or "Item property",
              "label": effect.get("evidence") or ""})


def _item_property_name(ctx):
    """The item one item_property effect names: the activation's weapon, else every item."""
    from ..equipment_properties import packet_weapon

    source = ctx.action.source_definition_id
    identity = packet_weapon(ctx.engine, ctx.actor.entity_id, ctx.typed or {}, source)
    if identity:
        return str(identity).split("#", 1)[0]
    _, key = weapon_item(ctx.engine, ctx.actor, ctx.action)
    return key or "*"


def carried_properties(engine, target):
    """All actually carried eligible items and their independently active properties.

    Live effects name the inventory item through item_key, implement_id/item or
    the native Mandate weapon action identity. Sibling numeric modifiers from
    that same activation belong to the same named property.
    """
    from ..carry import carrying_of, item_carrier
    from ..typed_executor import is_active_typed_condition
    from . import end_effect

    out = []
    for owner in engine.state.actors.values():
        for item in (carrying_of(engine, owner.entity_id) or {}).get("items", []):
            key = item["key"]
            if item.get("kind") == "armor" and not item.get("shield"):
                continue  # body armor is not one of Hollow the Weapon's item kinds
            if item_carrier(engine, owner, key) != target.entity_id:
                continue
            props = [dict(p) for p in item.get("cultivated_properties", [])
                     if not suppressed(engine, owner.entity_id, key, p["key"])]
            for holder in {owner.entity_id: owner, target.entity_id: target}.values():
                for iid, condition in holder.conditions.items():
                    if not is_active_typed_condition(condition):
                        continue
                    data = condition.data or {}
                    if any(field in data for field in ("held_by", "object_location", "dropped_at")):
                        continue  # possession/equipment state is not an active cultivated property
                    bound = (data.get("item_key") == key or
                             data.get("weapon") == item.get("weapon_action") and bool(item.get("weapon_action")) or
                             data.get("implement_id") == item.get("item_id") or
                             data.get("item") == item.get("item_id"))
                    if not bound or condition.condition_id in (HOLLOWED_ITEM, "condition:typed.dropped_item"):
                        continue
                    if condition.condition_id.startswith(("condition:typed.equipment_", "condition:typed.mark.")):
                        continue
                    members = [("condition", iid)]
                    members += [("modifier", mid) for mid, mod in holder.modifiers.items()
                                if mod.source_definition_id == condition.source_definition_id
                                and mod.source_actor_id == condition.source_actor_id
                                and not mod.target_field.startswith("suppressed:")]
                    props.append({"key": iid, "name": data.get("name") or data.get("label") or
                                  end_effect.describe(engine, "condition", condition),
                                  "holder": holder.entity_id, "members": members})
            if item.get("weapon_action") or item.get("shield") or props:
                out.append({"key": f"{owner.entity_id}|{key}", "item_key": key,
                            "owner": owner.entity_id, "name": item["name"], "properties": props})
    return out


def property_effect_allowed(ctx, row):
    key = row.get("item_property")
    if not key:
        return None
    owner, item = weapon_item(ctx.engine, ctx.actor, ctx.action)
    return False if item and suppressed(ctx.engine, owner, item, key) else None


def refinement_attack(ctx, actor):
    return refinement_penalty(ctx)


def refinement_damage(ctx, target, effect):
    return refinement_penalty(ctx)


def refinement_penalty(ctx):
    owner, key = weapon_item(ctx.engine, ctx.actor, ctx.action)
    if not key or not suppressed(ctx.engine, owner, key, "refinement"):
        return None
    from ..carry import carrying_of, item_of

    item = item_of(carrying_of(ctx.engine, owner), key=key) or {}
    return -sum(int(p.get("bonus") or 0) for p in item.get("cultivated_properties", [])
                if p["key"] == "refinement")


def refinement_ac(engine, target):
    from ..armour import is_worn_body_armor
    from ..carry import carrying_of

    return -sum(int(p.get("bonus") or 0)
                for item in (carrying_of(engine, target.entity_id) or {}).get("items", [])
                if (is_worn_body_armor(item) or item.get("shield"))
                for p in item.get("cultivated_properties", [])
                if p["key"] == "refinement" and suppressed(engine, target.entity_id, item["key"], p["key"])) or None
