"""Physical inventory identity shared by Blacksmith work and native tool checks.

An identity is (original inventory owner, item key), never a creature's label.
Queries follow journaled drop/transfer locations and never equip or create items.
Tool-check effects opt in with tool_item_key; without that explicit provenance a
check does not claim to use an inventory tool. No ability ids occur here.
"""
from . import armour, carry
from .attack_provenance import describe
from .weapon_delivery import physical_weapon_id


def carried_item(engine, owner_id, key):
    owner = engine.state.actors.get(owner_id)
    item = carry.item_of(carry.carrying_of(engine, owner_id), key=key)
    if owner is None or item is None:
        return None
    carrier_id, location = carry.item_location(engine, owner, item)
    carrier = engine.state.actors.get(carrier_id)
    if carrier is None or not carrier.active:
        return None
    kind = ('weapon' if item.get('weapon_action') else 'shield' if item.get('shield')
            else 'armor' if location == 'worn' and armour.is_worn_body_armor(item) else 'object')
    return {'owner': owner_id, 'key': key, 'carrier': carrier_id, 'kind': kind,
            'name': str(item.get('name') or 'Carried item'), 'item': dict(item)}


def inventory(engine):
    return [found for owner in engine.state.actors.values()
            for item in (carry.carrying_of(engine, owner.entity_id) or {}).get('items', [])
            if (found := carried_item(engine, owner.entity_id, item['key'])) is not None]


def attack_item(engine, actor, spec):
    """Bind the shared resolving weapon descriptor to its original inventory row.

    Explicit unarmed packets never borrow identity from a held weapon. Derived
    and borrowed attacks use the same ancestry contract as other weapon riders.
    """
    packet = describe(engine, actor, spec)
    if packet['delivery'] != 'weapon':
        return None
    source = packet['weapon_source_id']
    # Native borrowed actions keep an actor-local catalogue/grip identity.
    # Their possession binding names the original inventory weapon instead.
    # Apply that binding only here, after shared packet ancestry has resolved;
    # changing global weapon identity would invalidate the borrower's grip keys.
    weapon = engine.action_catalog.get(source)
    required = (weapon.parameters if weapon else packet['parameters']).get('requires_held_weapon')
    if required:
        source = physical_weapon_id(required)
    return next((found for found in inventory(engine)
                 if found['carrier'] == actor.entity_id and found['kind'] == 'weapon'
                 and (found['item'].get('weapon_action') or '').split('#')[0] == source), None)


def tool_use(engine, actor, effect):
    """Native consumer's opt-in exact tool identity, only while actually carried."""
    key = effect.get('tool_item_key')
    if not isinstance(key, str) or not key:
        return None
    owner = effect.get('tool_owner_id') or actor.entity_id
    found = carried_item(engine, owner, key)
    if found is None or found['carrier'] != actor.entity_id or found['kind'] != 'object':
        return None
    return {'owner': owner, 'key': key}



import json
from typing import Any

from .catalog_queries import owned_actions

DESTROYED = "condition:typed.destroyed_item"


def _retirement_id(condition_id: str) -> bool:
    return condition_id == DESTROYED or condition_id.startswith("condition:typed.unmaking_broken.")


def retirement_record(row: Any) -> bool:
    """Shared by lifecycle queries and weapon_delivery, including saved Channels.

    Old Channel breakage records carry only ``disables_action``. Read their
    existing identity without rewriting the saved condition or journal.
    """
    return _retirement_id(row.condition_id)


def identity(owner_id: str, key: str) -> str:
    """Stable inventory identity, also used by scoundrel transfers and objects."""
    return f"{owner_id}|{key}"


def is_destroyed(actor: Any, *, key: str = "", weapon: str = "") -> bool:
    """Pure retirement query; absent records leave every other item unchanged."""
    weapon = weapon.split("#", 1)[0]
    return actor is not None and any(
        retirement_record(row) and (
            (key and row.data.get("item_key") == key)
            or (weapon and row.data.get("disables_action") == weapon))
        for row in actor.conditions.values())


def _weapon_owner(engine: Any, actor: Any, weapon: str) -> tuple[Any, str]:
    weapon = weapon.split("#", 1)[0]
    action = engine.action_catalog.get(weapon)
    if action is not None and action.parameters.get("requires_held_weapon"):
        weapon = str(action.parameters["requires_held_weapon"])
        action = engine.action_catalog.get(weapon)
    owner = engine.state.actors.get(action.owner_id) if action is not None else None
    return owner or actor, weapon


def weapon_destroyed(engine: Any, actor: Any, weapon: str) -> bool:
    """Equipment/delivery query including a borrowed item's original owner."""
    owner, weapon = _weapon_owner(engine, actor, weapon)
    return is_destroyed(owner, weapon=weapon)


def carrying_view(carrying: dict[str, Any] | None, actor: Any) -> dict[str, Any] | None:
    """Read the original inventory through its owner's one retirement record.

    No owner (nothing retired can be recorded) leaves the recorded carrying unchanged, so readers that
    only hold compiled rows pay nothing for a lifecycle they do not use.
    """
    if carrying is None or actor is None or not any(map(retirement_record, actor.conditions.values())):
        return carrying
    retired = [item for item in carrying.get("items") or []
               if is_destroyed(actor, key=str(item.get("key") or ""))]
    if not retired:
        return carrying
    from .carry import pounds
    keys = {item["key"] for item in retired}
    weight = max(0, pounds(carrying.get("weight_lb")) - sum(pounds(item.get("weight_lb")) for item in retired))
    return {**carrying, "items": [item for item in carrying.get("items") or [] if item.get("key") not in keys],
            "weight_lb": f"{weight:g}", "over": weight > int(carrying.get("capacity_lb") or 0)}


def journey_carrying(actor: dict[str, Any]) -> dict[str, Any] | None:
    """Journey readers use the same snapshot record, not the original bundle."""
    from types import SimpleNamespace
    from .gate2_runtime_models import ConditionInstance
    conditions = {key: ConditionInstance.model_validate(json.loads(row))
                  for key, row in actor.get("encounter_snapshot", {}).get("conditions", {}).items()}
    return carrying_view(actor["bundle"].get("carrying"), SimpleNamespace(conditions=conditions))


def destroy(engine: Any, owner: Any, *, source: str, key: str = "",
            weapon: str = "", actor_id: str | None = None, why: str = "destroyed") -> bool:
    """The only item-destruction writer; True exactly once per physical item.

    Call after an effect's prevention/protection has resolved. Keys identify real
    inventory rows; weapon-only channels without an inventory row retain their
    exact action identity. Custody never changes the original inventory owner.
    Old placement/readiness receipts are history, not a way to recreate an item.
    """
    from . import carry
    if weapon and not key:
        owner, weapon = _weapon_owner(engine, owner, weapon)
    item = carry.item_of(carry.carried_identity(engine, owner.entity_id),
                         key=key, weapon_action=weapon)
    if item is not None:
        key = str(item["key"])
        weapon = str(item.get("weapon_action") or weapon)
    elif key or not weapon:
        return False
    if is_destroyed(owner, key=key, weapon=weapon):
        return False
    name = str((item or {}).get("name") or
               getattr(engine.action_catalog.get(weapon), "display_name", "Item")).removesuffix(" attack")
    data = {"label": f"{name} is destroyed ({why}); it cannot be equipped or used."}
    if key:
        data.update(item_key=key, object_id=identity(owner.entity_id, key))
    if weapon:
        data["disables_action"] = weapon
    engine._apply_condition(owner, DESTROYED, source, actor_id or owner.entity_id,
                            expires_on="UNTIL_REMOVED", data=data, unavoidable=True)
    # Retire placement receipts, not merely their visual hand occupant. Native
    # pickup/recovery also reads these records; debris is not a dropped weapon.
    for filed in engine.state.actors.values():
        for iid, row in list(filed.conditions.items()):
            placement = row.data or {}
            if not (placement.get("held_by") or placement.get("dropped_at")):
                continue
            physical = str(placement.get("object_id") or identity(filed.entity_id, str(placement.get("item_key") or "")))
            if ((key and physical == identity(owner.entity_id, key))
                    or (weapon and placement.get("disables_action") == weapon)):
                del filed.conditions[iid]
                engine._append_event("CONDITION_REMOVED", source, actor_id=actor_id or owner.entity_id,
                    target_ids=(filed.entity_id,), payload={"condition_id": row.condition_id, "instance_id": iid})
        retired_actions = {action.source_definition_id for action in engine.action_catalog.values()
                           if weapon and action.owner_id == filed.entity_id
                           and (action.source_definition_id == weapon or action.parameters.get("requires_held_weapon") == weapon)}
        readiness = {action: ready for action, ready in filed.equipment_readiness.items() if action not in retired_actions}
        if readiness != filed.equipment_readiness:
            filed.equipment_readiness = readiness
            engine._append_event("EQUIPMENT_READINESS_SET", source, actor_id=filed.entity_id,
                                 target_ids=(filed.entity_id,), payload={"readiness": readiness})
    # A physical object's map representation derives from the same retirement,
    # whether it was broken in hand, thrown, or damaged on the map.
    obj = engine.state.objects.get(identity(owner.entity_id, key)) if key else None
    if obj is not None and not obj.destroyed:
        engine._update_object(obj.model_copy(update={"destroyed": True, "current_hp": 0}),
                              source, actor_id or owner.entity_id)
    for creature in engine.state.actors.values():
        carry.refresh(engine, creature, source)
    return True


CRACK = "condition:typed.crack."


def last_weapon(engine: Any, holder: Any) -> str:
    """What ``holder`` last attacked with (its action)."""
    return next((str(event.source_definition_id) for event in reversed(engine.events)
                 if event.event_type == "ATTACK_ROLLED" and event.actor_id == holder.entity_id), "").split("#")[0]


def strike_weapon(ctx: Any, eff: dict[str, Any]) -> None:
    """The weapon the target last attacked with: a plain one is destroyed, a magical one suffers the row's ``effects``
    (their roll_modifier rows speak of that weapon alone). Artifacts and its own body take nothing."""
    from . import carry
    from .typed_executor import run_effects

    engine, holder = ctx.engine, ctx.target
    owner, weapon = _weapon_owner(engine, holder, last_weapon(engine, holder))
    action = engine.action_catalog.get(weapon)
    if action is None or ".natural." in weapon or ".unarmed." in weapon or is_destroyed(owner, weapon=weapon):
        return
    item = carry.item_of(carry.carried_identity(engine, owner.entity_id), weapon_action=weapon) or {}
    if item.get("artifact"):
        ctx.rider(f"{item['name']} is an artifact and takes no harm.")
    elif item.get("cultivated_properties") or (((action.parameters or {}).get("typed") or {}).get("weapon") or {}).get("refinement"):
        run_effects(ctx, [{**row, "scope": {"weapon": weapon}} if row["type"] == "roll_modifier" else row for row in eff["effects"]])
    else:
        destroy(engine, owner, source=ctx.source, weapon=weapon, why="shattered")


def crack(engine: Any, holder: Any, *, source: str, other: Any = None, shield_first: bool = False) -> None:
    """One Crack on the weapon ``holder`` last attacked with, or with ``shield_first`` on the Shield it wields. It breaks at 3, a refined one at 2 + its refinement; artifacts take none. A "would_crack" line may stop it
    ("prevent_crack"); a "cracked" line hears of one that landed (actor: the holder, subject: ``other``)."""
    from . import carry, typed_reactions
    from .armour import shield_item_key, wielding_a_shield

    key = shield_item_key(engine, holder) if shield_first and wielding_a_shield(engine, holder) else None
    weapon = "" if key else last_weapon(engine, holder)
    action = engine.action_catalog.get(weapon)
    profile = ((action.parameters or {}).get("typed") or {}).get("weapon") if action is not None else None
    if key is None and (not profile or ".natural." in weapon or ".unarmed." in weapon or is_destroyed(holder, weapon=weapon)):
        return  # no weapon of its own to crack
    item = carry.item_of(carry.carried_identity(engine, holder.entity_id), key=key or "", weapon_action=weapon) or {}
    if item.get("artifact"):
        return
    event = {"actor": holder, "subject": other or holder, "source_id": weapon or None}
    holder.turn_flags.pop("crack_prevented", None)
    typed_reactions.on_event(engine, {"kind": "would_crack", **event})
    if holder.turn_flags.pop("crack_prevented", False):
        return
    condition_id = CRACK + (key or weapon).replace("action:typed.", "")
    old = next((c for c in holder.conditions.values() if c.condition_id == condition_id), None)
    count = 1 + (int(old.data["count"]) if old else 0)
    limit = 2 + max(1, int((profile or {}).get("refinement") or 0))
    name = str(item.get("name") or (action.display_name if action is not None else "Weapon")).removesuffix(" attack")
    if key and count >= limit:
        typed_reactions.on_own_event(engine, holder, other, "shield_breaking")
        if holder.turn_flags.pop("crack_prevented", False):
            return
    if old:
        engine._remove_condition(holder, condition_id, old.source_definition_id)
    if count >= limit:
        destroy(engine, holder, source=source, key=key or "", weapon=weapon, why="cracked apart")
    else:
        engine._apply_condition(holder, condition_id, source, holder.entity_id, expires_on="UNTIL_REMOVED",
                                data={"label": f"{name}: Crack {count} of {limit}", "count": count}, unavoidable=True)
    typed_reactions.on_event(engine, {"kind": "cracked", **event})
    typed_reactions.dispatch_creature_reactions(engine, holder, "cracked", source_id=weapon or None)


def mend_crack(engine: Any, holder: Any, *, source: str) -> bool:
    """Clear one Crack from one of holder's weapons; False when none is cracked."""
    old = next((c for c in holder.conditions.values() if c.condition_id.startswith(CRACK)), None)
    if old is None:
        return False
    engine._remove_condition(holder, old.condition_id, old.source_definition_id)
    if old.data["count"] > 1:
        engine._apply_condition(holder, old.condition_id, source, holder.entity_id, expires_on="UNTIL_REMOVED", unavoidable=True,
                                data={"label": old.data["label"].replace(f"Crack {old.data['count']} ", f"Crack {old.data['count'] - 1} "), "count": old.data["count"] - 1})
    return True


def object_record(obj: Any, engine: Any) -> Any:
    """The native object upsert reads retirement before recording any projection.

    A stale carried/thrown representation cannot recreate a destroyed inventory
    identity. Noninventory map objects and nonretired items are unchanged.
    """
    owner_id, sep, key = obj.object_id.partition("|")
    owner = engine.state.actors.get(owner_id)
    if sep and is_destroyed(owner, key=key):
        return obj.model_copy(update={"destroyed": True, "current_hp": 0})
    return obj


def destroyed_object(engine: Any, event: Any) -> None:
    """All native OBJECT_UPDATED writers retire real inventory identities.

    Constructs/scenery have no matching inventory identity and remain inert.
    This native checkpoint also sees nested events and Gate2-only fights.
    """
    if event.event_type != "OBJECT_UPDATED":
        return
    obj = event.payload.get("object") or {}
    if not obj.get("destroyed"):
        return
    owner_id, sep, key = str(obj.get("object_id") or "").partition("|")
    owner = engine.state.actors.get(owner_id)
    if sep and owner is not None:
        destroy(engine, owner, key=key, source=event.source_definition_id, actor_id=event.actor_id)


def _destroyed_delivery(engine: Any, actor: Any, action: Any) -> bool:
    """Whether the weapon this action delivers is retired: read on that weapon's owner only."""
    if action is None:
        return False
    from .weapon_delivery import weapon_identity
    typed = (action.parameters or {}).get("typed") or {}
    weapon = weapon_identity(engine, action.source_definition_id, typed, action.parameters, owner_id=actor.entity_id)
    return bool(weapon and weapon_destroyed(engine, actor, weapon))


def destroyed_delivery(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Retired weapons cannot deliver attacks/techniques, including old catalogs."""
    return False if _destroyed_delivery(engine, actor, action) else None


def destroyed_opportunity(engine: Any, reactor: Any, mover: Any) -> bool | None:
    for action in owned_actions(engine, reactor.entity_id):
        if ((action.parameters or {}).get("typed") or {}).get("opportunity_of"):
            if _destroyed_delivery(engine, reactor, action):
                return False
    return None


def journey_inventory(state: dict[str, Any], viewer_id: str | None) -> dict[str, Any] | None:
    """Project inventory in journey.py's disposable view copy, not persisted state."""
    for actor in state["actors"].values():
        if actor.get("encounter_snapshot"):
            current = journey_carrying(actor)
            if current is not actor["bundle"].get("carrying"):
                actor["bundle"]["carrying"] = current
    return state


# ---- folded from combat/ext/item_cultivation.py ----
from .treasure_equipment import given_item_key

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
        (c.condition_id == HOLLOWED_ITEM
         and (c.data or {}).get("item_key") == item_key
         and (c.data or {}).get("property_id") == property_id)
        or item_key in (((c.data or {}).get("rule") or {}).get("items_suppressed") or ())
        for c in owner.conditions.values())


def suppress_item(ctx, eff):
    """One property of a magic item the target carries, picked by the user, does nothing for the row's duration; "all": every one of the
    item the user picks."""
    from . import effect_endings
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import run_effects

    items = carried_properties(ctx.engine, ctx.target)
    found = {item["key"]: (item, item["properties"]) for item in items if item["properties"]} if eff.get("all") else {
        f"{item['key']}|{prop['key']}": (item, [prop]) for item in items for prop in item["properties"]}
    if not found:
        return
    labels = {key: item["name"] if eff.get("all") else f"{item['name']}: {props[0]['name']}" for key, (item, props) in found.items()}
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "suppress_item", ctx.source, ctx.target.entity_id), ctx.actor, CHOICE + "suppress_item",
                 list(found), labels=labels, name=ctx.action.display_name, prompt=f"{ctx.action.display_name}: which property goes quiet?") \
        if len(found) > 1 else list(found)
    for key in picked[:1]:
        item, props = found[key]
        for prop in props:
            if "members" in prop:  # a running effect on the item, not a property built into it
                holder = ctx.engine.state.actors[prop["holder"]]
                for kind, member in prop["members"]:
                    effect_endings.suppress(holder, kind, member, (holder.conditions if kind == "condition" else holder.modifiers)[member], engine=ctx.engine,
                                            by=ctx.actor, rounds={"one_minute": 10, "end_of_current_turn": 0}.get(eff["duration"], 1),
                                            at="start" if "START" in eff.get("expires_on", "") else "end")
                continue
            run_effects(ctx, [{"type": "condition", "applies_to": "target", "condition": "hollowed_item", "duration": eff["duration"],
                               **({"expires_on": eff["expires_on"]} if "expires_on" in eff else {}),
                               "condition_data": {"label": f"Suppressed: {item['name']}: {prop['name']}", "item_key": item["item_key"], "property_id": prop["key"]}}])


def weapon_item(engine, actor, action):
    """Original inventory identity, including a borrowed weapon's attack variants."""
    from .weapon_delivery import physical_weapon_id

    physical = ((action.parameters or {}).get("requires_held_weapon") or
                physical_weapon_id(action.source_definition_id, action.parameters))
    original = engine.action_catalog.get(physical) or action
    owner = original.owner_id or actor.entity_id
    from .carry import carrying_of, item_of

    item = item_of(carrying_of(engine, owner), weapon_action=physical)
    return owner, item["key"] if item is not None else None


def carried_properties(engine, target):
    """All actually carried eligible items and their independently active properties.

    Live effects name the inventory item through item_key, implement_id/item or
    the native Mandate weapon action identity. Sibling numeric modifiers from
    that same activation belong to the same named property.
    """
    from .carry import carrying_of, item_carrier
    from .typed_executor import is_active_typed_condition
    from . import effect_endings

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
                                  effect_endings.describe(engine, "condition", condition),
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
    from .carry import carrying_of, item_of

    item = item_of(carrying_of(ctx.engine, owner), key=key) or {}
    return -sum(int(p.get("bonus") or 0) for p in item.get("cultivated_properties", [])
                if p["key"] == "refinement")


def refinement_ac(engine, target):
    from .armour import is_worn_body_armor
    from .carry import carrying_of
    from .typed_executor import condition_rules

    plain = any(rule.get("armor_unrefined") for rule in condition_rules(target))  # its armor and shield have lost their magic
    return -sum(int(p.get("bonus") or 0)
                for item in (carrying_of(engine, target.entity_id) or {}).get("items", [])
                if (is_worn_body_armor(item) or item.get("shield"))
                for p in item.get("cultivated_properties", [])
                if p["key"] == "refinement" and (plain or suppressed(engine, target.entity_id, item["key"], p["key"]))) or None
