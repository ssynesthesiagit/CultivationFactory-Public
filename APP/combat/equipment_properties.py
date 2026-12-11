"""Equipment-property arithmetic shared by Imbuement and damage defenses.

An enhancement replaces, rather than adds to, the compiled magical bonus.
Suppression removes magical numeric bonuses, not independent properties or
mundane ability/training bonuses. All queries are pure. Weapon ancestry is the
same public weapon_delivery contract used by attacks and hand occupancy.

Held-item properties live here too: ``apply_item_property`` is the one general
``item_property`` effect block; it stores the property as condition data on the
effect's subject, and ``held_properties`` reads it back for a held or worn item
at the attack, damage and defense seams (typed_executor, typed_reactions).
"""


def packet_weapon(engine, typed, source=None):
    """Resolve a catalogue packet or explicit delivery to one physical weapon.

    ``source`` is the catalogue action the packet came from. A resolving packet
    is a copy of that action's typed (typed_executor.resolve_typed copies it to
    set its numbers), so the caller's own action, not the copy's content, names
    the weapon. Without a catalogue source, only explicit delivery metadata is
    followed; an unknown packet never borrows the actor's best weapon or guesses
    from an item/display name.
    """
    from .weapon_delivery import weapon_identity
    catalog = getattr(engine, "action_catalog", {}) or {}
    action = catalog.get(source) if source else None
    if action is None and source:
        action = catalog.get(str(source).split("#", 1)[0])  # a variant keeps its base action's delivery data
    if action is not None:
        # Catalogue entries are duck-typed packets as well as full definitions
        # (weapon_delivery reads owner_id the same way): read both fields
        # through getattr so a packet row without them resolves by its source.
        parameters = getattr(action, "parameters", None) or {}
        return weapon_identity(engine, source, parameters.get("typed") or {}, parameters,
                               owner_id=getattr(action, "owner_id", None))
    delivery = typed.get("delivered_by") or typed.get("weapon_source_id") or typed.get("opportunity_of")
    if delivery:
        action = catalog.get(delivery)
        parameters = (getattr(action, "parameters", None) or {}) if action else {}
        return weapon_identity(engine, delivery, parameters.get("typed") or {}, parameters)
    return None


def enhancement_delta(compiled, rules, channel):
    """One channel's change from the bonus already folded into its base total."""
    relevant = [r for r in rules if channel in r.get("magic_channels", ())]
    if not relevant:
        return 0
    if any(r.get("suppress_magic") for r in relevant):
        return -int(compiled)
    return max([int(compiled), *(int(r.get("magic_bonus") or 0) for r in relevant)]) - int(compiled)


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
    from .carry import lost_to_another_hand, owned_item_location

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
    from .typed_executor import is_active_typed_condition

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

    Identity comes from packet_weapon (the one delivery contract) and the
    catalogue action the packet resolved from; possession from
    weapon_delivery.available_weapons and the inventory through combat/carry. No
    second item store is created.
    """
    from .carry import carrying_of, item_of
    from .weapon_delivery import available_weapons, weapon_item

    identity = packet_weapon(engine, typed or {}, source)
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
    from .typed_amounts import formula_value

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

    The property lands on the effect's subject: an ``ally``/``target`` row
    (Weapon Hymn tunes another creature's weapon) names that creature and its
    weapon, never the caster's, and an unnamed ally/target row names nobody;
    other rows are the actor's own held item. Data form:
    item_properties: [{item, properties}] on the subject. Values are the
    authority's own JSON data (no Python objects, no floats); the condition
    carries the activation's expiry and survives table commit/reload like any
    other condition. Returns False when no one item can be named (the subject
    holds several weapons and the activation names none): the printed rows
    grant the property to one chosen weapon, so granting it to every weapon
    the subject holds would invent a wider grant; the caller leaves the
    clause as a GM rider instead.
    """
    properties = effect.get("properties")
    if not isinstance(properties, dict) or not properties:
        return False
    if effect.get("applies_to") in ("ally", "target"):
        subject = ctx.target
        if subject is None:
            return False
    else:
        subject = ctx.actor
    name = _item_property_name(ctx, subject)
    if name is None:
        return False
    ctx.engine._apply_condition(
        subject, "condition:typed.item_property", ctx.source, ctx.actor.entity_id,
        expires_on=ctx.expires_on() or "END_OF_HOLDER_NEXT_TURN",
        data={"item_properties": [{"item": name, "properties": dict(properties)}],
              "name": effect.get("name") or "Item property",
              "label": effect.get("evidence") or ""})
    return True


def _item_property_name(ctx, subject):
    """The item one item_property effect names for its subject, or None.

    The activation's own weapon packet when the subject is the actor and that
    packet resolves to a weapon the actor holds; otherwise the subject's sole
    held weapon; otherwise None -- with several weapons in hand and no packet
    naming one, no reader may guess which weapon the row chose ("*" would
    grant the property to every weapon held, which no printed row grants).
    """
    from .weapon_delivery import available_weapons

    weapons = available_weapons(ctx.engine, subject, include_busy=True)
    if subject is ctx.actor:
        identity = packet_weapon(ctx.engine, ctx.typed or {}, ctx.action.source_definition_id)
        base = str(identity).split("#", 1)[0] if identity else None
        if base in weapons:
            return base
    if len(weapons) == 1:
        return str(next(iter(weapons))).split("#", 1)[0]
    return None
